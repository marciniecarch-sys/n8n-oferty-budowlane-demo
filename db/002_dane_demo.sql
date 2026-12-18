-- Dane demonstracyjne. Wszystkie firmy, emaile i numery są zmyślone (.test TLD).
\c oferty oferty

-- Dostawcy: 8 zmyślonych hurtowni z sekcji 5 ZADANIA.
INSERT INTO dostawcy (id, nazwa, email) VALUES
  (1, 'StalMax Demo',           'stalmax@hurt.test'),
  (2, 'Hurt-Bud Demo',          'hurtbud@hurt.test'),
  (3, 'ŻelBet Demo',            'zelbet@hurt.test'),
  (4, 'Metal-Pol Demo',         'metalpol@hurt.test'),
  (5, 'Prętex Demo',            'pretex@hurt.test'),
  (6, 'Stalownia Północ Demo',  'stalowniapn@hurt.test'),
  (7, 'Cicha Hurtownia Demo',   'cicha@hurt.test'),
  (8, 'Tani-Stal Demo',         'tanistal@hurt.test');

-- Zapytanie ZAP-001: termin dynamiczny (dziś + 3 dni), status SZKIC.
INSERT INTO zapytania (id, budowa, termin, status) VALUES
  ('ZAP-001',
   'Osiedle Testowe, budynek B',
   (current_date + interval '3 days')::date,
   'SZKIC');

-- Pozycje ZAP-001 z sekcji 5 ZADANIA.
INSERT INTO pozycje (zapytanie_id, nr, opis, ilosc, jm) VALUES
  ('ZAP-001', 1, 'Pręt żebrowany B500SP fi 12',     4.2, 't'),
  ('ZAP-001', 2, 'Pręt żebrowany B500SP fi 8',      1.1, 't'),
  ('ZAP-001', 3, 'Siatka zbrojeniowa fi 6, 15x15', 40.0, 'szt');

-- Odbiorcy ZAP-001: wszyscy 8 dostawców, bez wyslano/przypomniano/odpowiedziano.
INSERT INTO odbiorcy (zapytanie_id, dostawca_id) VALUES
  ('ZAP-001', 1),
  ('ZAP-001', 2),
  ('ZAP-001', 3),
  ('ZAP-001', 4),
  ('ZAP-001', 5),
  ('ZAP-001', 6),
  ('ZAP-001', 7),
  ('ZAP-001', 8);
