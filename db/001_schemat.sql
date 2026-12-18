-- Przelacz na baze oferty i role oferty (schemat nalezy do aplikacji, nie do postgres).
\c oferty oferty

CREATE TABLE ustawienia (
  klucz text PRIMARY KEY,
  wartosc text NOT NULL
);
INSERT INTO ustawienia VALUES ('dni_przesuniecia', '0');

-- Wirtualny zegar demo. Cała logika terminów używa teraz(), nigdy now().
CREATE FUNCTION teraz() RETURNS timestamptz LANGUAGE sql STABLE AS $$
  SELECT now() + (SELECT wartosc::int FROM ustawienia
                  WHERE klucz = 'dni_przesuniecia') * interval '1 day'
$$;

CREATE TABLE dostawcy (
  id int PRIMARY KEY,
  nazwa text NOT NULL,
  email text UNIQUE NOT NULL
);

CREATE TABLE zapytania (
  id text PRIMARY KEY CHECK (id ~ '^ZAP-[0-9]{3}$'),
  budowa text NOT NULL,
  termin date NOT NULL,
  status text NOT NULL DEFAULT 'SZKIC'
    CHECK (status IN ('SZKIC','WYSYLANIE','WYSLANE','ZAMKNIETE')),
  raport_wyslano timestamptz
);

CREATE TABLE pozycje (
  zapytanie_id text REFERENCES zapytania(id) ON DELETE CASCADE,
  nr int,
  opis text NOT NULL,
  ilosc numeric(12,3) NOT NULL CHECK (ilosc > 0),
  jm text NOT NULL CHECK (jm IN ('t','kg','szt')),
  PRIMARY KEY (zapytanie_id, nr)
);

CREATE TABLE odbiorcy (
  zapytanie_id text REFERENCES zapytania(id) ON DELETE CASCADE,
  dostawca_id int REFERENCES dostawcy(id),
  wyslano timestamptz,
  przypomniano timestamptz,
  odpowiedziano timestamptz,
  PRIMARY KEY (zapytanie_id, dostawca_id)
);

CREATE TABLE wiadomosci (
  message_id text PRIMARY KEY,
  zapytanie_id text REFERENCES zapytania(id) ON DELETE CASCADE,
  dostawca_id int REFERENCES dostawcy(id),
  nadawca text NOT NULL,
  temat text,
  tresc text,
  typ text NOT NULL CHECK (typ IN ('OFERTA','AUTOODPOWIEDZ','NIEDOPASOWANA')),
  zalacznik_nazwa text,
  zalacznik_base64 text,
  otrzymano timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE oferty (
  id serial PRIMARY KEY,
  zapytanie_id text NOT NULL REFERENCES zapytania(id) ON DELETE CASCADE,
  dostawca_id int NOT NULL REFERENCES dostawcy(id),
  message_id text UNIQUE NOT NULL REFERENCES wiadomosci(message_id) ON DELETE CASCADE,
  aktualna boolean NOT NULL DEFAULT true,
  zrodlo text NOT NULL CHECK (zrodlo IN ('PDF','XLSX','TRESC','SKAN')),
  transport_kwota numeric(12,2),
  transport_typ text CHECK (transport_typ IN ('NETTO','BRUTTO','NIEZNANY')),
  transport_vat numeric(4,2),
  termin_dostawy text,
  waznosc text,
  uwagi text,
  status text NOT NULL CHECK (status IN ('DO_SPRAWDZENIA','GOTOWA','ODRZUCONA')),
  powody text[] NOT NULL DEFAULT '{}',
  zatwierdzono timestamptz
);
-- Nowa oferta tej samej firmy zastępuje poprzednią, historia zostaje.
CREATE UNIQUE INDEX jedna_aktualna ON oferty (zapytanie_id, dostawca_id) WHERE aktualna;

CREATE TABLE oferta_pozycje (
  oferta_id int REFERENCES oferty(id) ON DELETE CASCADE,
  nr int,
  cena numeric(12,4) NOT NULL CHECK (cena > 0),
  jm text NOT NULL CHECK (jm IN ('t','kg','szt')),
  typ_ceny text NOT NULL CHECK (typ_ceny IN ('NETTO','BRUTTO','NIEZNANY')),
  vat numeric(4,2),
  cytat text,
  PRIMARY KEY (oferta_id, nr)
);

CREATE TABLE log_zdarzen (
  id bigserial PRIMARY KEY,
  czas timestamptz NOT NULL DEFAULT now(),
  workflow text NOT NULL,
  poziom text NOT NULL CHECK (poziom IN ('INFO','UWAGA','BLAD')),
  opis text NOT NULL
);

-- Cena netto w jednostce z zapytania. NULL = nie da się uczciwie porównać.
CREATE VIEW ceny_porownywalne AS
SELECT o.id AS oferta_id, o.zapytanie_id, o.dostawca_id, p.nr, p.ilosc,
  CASE op.typ_ceny
    WHEN 'NETTO' THEN op.cena
    WHEN 'BRUTTO' THEN op.cena / (1 + op.vat)
  END
  * CASE
      WHEN op.jm = p.jm THEN 1
      WHEN op.jm = 'kg' AND p.jm = 't' THEN 1000
      WHEN op.jm = 't' AND p.jm = 'kg' THEN 0.001
    END AS cena_netto
FROM oferty o
JOIN pozycje p ON p.zapytanie_id = o.zapytanie_id
LEFT JOIN oferta_pozycje op ON op.oferta_id = o.id AND op.nr = p.nr
WHERE o.aktualna;

CREATE VIEW porownanie AS
WITH sumy AS (
  SELECT o.id AS oferta_id, o.zapytanie_id, d.nazwa, o.status, o.powody,
    round(sum(c.cena_netto * c.ilosc), 2) AS towar_netto,
    round(CASE o.transport_typ
      WHEN 'NETTO' THEN o.transport_kwota
      WHEN 'BRUTTO' THEN o.transport_kwota / (1 + o.transport_vat)
    END, 2) AS transport_netto,
    count(*) FILTER (WHERE c.cena_netto IS NULL) AS brak_pozycji
  FROM oferty o
  JOIN dostawcy d ON d.id = o.dostawca_id
  JOIN ceny_porownywalne c ON c.oferta_id = o.id
  WHERE o.aktualna
  GROUP BY o.id, d.nazwa
), ocena AS (
  SELECT *, (brak_pozycji = 0 AND transport_netto IS NOT NULL) AS kompletna,
    towar_netto + transport_netto AS razem_netto
  FROM sumy
)
SELECT *, CASE WHEN kompletna AND status = 'GOTOWA' THEN
    rank() OVER (PARTITION BY zapytanie_id, (kompletna AND status = 'GOTOWA')
                 ORDER BY razem_netto) END AS miejsce
FROM ocena;
