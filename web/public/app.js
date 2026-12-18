/* =========================================================
   Zbieracz ofert budowlanych — logika strony demo
   - odświeżanie co 2 s
   - XSS: zawsze textContent, nigdy innerHTML dla danych zewnętrznych
   - Esc zamyka modal, Enter wysyła formularz w sekcji "Do sprawdzenia"
   ========================================================= */

(function () {
  "use strict";

  // --------------------------- Stałe ------------------------------------
  var ZAP_ID = "ZAP-001";
  var API_SZCZEGOLY = "/api/zapytania/szczegoly?id=" + encodeURIComponent(ZAP_ID);
  var API_STATUS    = "/api/demo/status";
  var API_WYSLIJ    = "/api/zapytania/wyslij";
  var API_ZATWIERDZ = "/api/oferty/zatwierdz";
  var API_ODRZUC    = "/api/oferty/odrzuc";
  var API_NAST_DZIEN = "/api/demo/nastepny-dzien";
  var API_RESET      = "/api/demo/reset";
  var API_DOKUMENT   = "/api/oferty/dokument";
  var ODSWIEZ_MS = 2000;

  // Stan w pamięci sesji (nie ufamy danym z serwera, kopiujemy co render)
  var stanOfertRoboczy = {}; // { oferta_id: { pozycje: [...], transport_kwota, transport_typ, ... } }
  var ostatnieOferty = {};   // { oferta_id: pelny_obiekt_z_api }
  var otwartyDokumentId = null;

  // --------------------------- Pomocnicze -------------------------------

  function $(id) { return document.getElementById(id); }

  /** Bezpieczne wstawianie tekstu. Nigdy innerHTML dla danych zewnętrznych. */
  function setText(el, text) {
    if (!el) return;
    el.textContent = text == null ? "" : String(text);
  }

  /** Format kwoty: 19690 -> "19 690,00 zł". Spacja jako separator tysięcy, przecinek dziesiętny. */
  function formatujKwote(n) {
    if (n == null || n === "" || isNaN(Number(n))) return "—";
    var v = Number(n);
    var znak = v < 0 ? "-" : "";
    v = Math.abs(v);
    // Zaokrąglenie do 2 miejsc
    var calosc = Math.floor(v);
    var reszta = Math.round((v - calosc) * 100);
    if (reszta === 100) { calosc += 1; reszta = 0; }
    var caloscStr = String(calosc);
    // Grupowanie trójkami spacjami (nierozdzielającymi  )
    var grupy = [];
    while (caloscStr.length > 3) {
      grupy.unshift(caloscStr.slice(-3));
      caloscStr = caloscStr.slice(0, -3);
    }
    grupy.unshift(caloscStr);
    var reszStr = (reszta < 10 ? "0" : "") + reszta;
    return znak + grupy.join(" ") + "," + reszStr + " zł";
  }

  /** Format ilości liczbowej z przecinkiem dziesiętnym. */
  function formatujIlosc(n) {
    if (n == null || n === "") return "—";
    var v = Number(n);
    if (isNaN(v)) return String(n);
    var s = v.toString();
    // Usuwamy końcowe zera z części dziesiętnej, ale zostawiamy sens
    if (s.indexOf(".") >= 0) {
      s = s.replace(/0+$/, "").replace(/\.$/, "");
    }
    return s.replace(".", ",");
  }

  /** Format czasu: "2026-12-17T12:34:56Z" -> "17.12.2026 12:34" */
  function formatujCzas(iso) {
    if (!iso) return "—";
    try {
      var d = new Date(iso);
      if (isNaN(d.getTime())) return String(iso);
      function pad(n) { return (n < 10 ? "0" : "") + n; }
      return pad(d.getDate()) + "." + pad(d.getMonth() + 1) + "." + d.getFullYear()
        + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
    } catch (e) {
      return String(iso);
    }
  }

  function formatujDate(iso) {
    if (!iso) return "—";
    try {
      var d = new Date(iso);
      if (isNaN(d.getTime())) return String(iso);
      function pad(n) { return (n < 10 ? "0" : "") + n; }
      return pad(d.getDate()) + "." + pad(d.getMonth() + 1) + "." + d.getFullYear();
    } catch (e) {
      return String(iso);
    }
  }

  function wyczysc(el) {
    if (!el) return;
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function utworz(tag, klasa, tekst) {
    var el = document.createElement(tag);
    if (klasa) el.className = klasa;
    if (tekst != null) el.textContent = String(tekst);
    return el;
  }

  function pastylkaStatus(typ, ikona, tekst) {
    var span = utworz("span", "status status-" + typ);
    span.setAttribute("role", "status");
    span.setAttribute("aria-label", tekst);
    var ik = utworz("span", "status-ikon", ikona);
    ik.setAttribute("aria-hidden", "true");
    span.appendChild(ik);
    // Tekst OBOK ikony — zawsze, nie tylko kolor
    span.appendChild(document.createTextNode(tekst));
    return span;
  }

  function statusOdbiorcyPastylka(odb) {
    // Priorytet: odpowiedź > autoodpowiedź > przypomnienie > wysłano > brak
    if (odb.odpowiedziano) return pastylkaStatus("odp", "✓", "Odpowiedź");
    if (odb.autoodpowiedz) return pastylkaStatus("auto", "⏸", "Autoodpowiedź");
    if (odb.przypomniano)  return pastylkaStatus("przyp", "↻", "Przypomniano");
    if (odb.wyslano)       return pastylkaStatus("wysl", "✉", "Wysłano");
    return pastylkaStatus("brak", "○", "Brak odpowiedzi");
  }

  function statusOfertyPastylka(status) {
    if (status === "GOTOWA")          return pastylkaStatus("gotowa", "✓", "Gotowa");
    if (status === "DO_SPRAWDZENIA")  return pastylkaStatus("sprawdz", "!", "Do sprawdzenia");
    if (status === "ODRZUCONA")       return pastylkaStatus("odrz", "✕", "Odrzucona");
    return pastylkaStatus("brak", "○", String(status || "—"));
  }

  // --------------------------- fetch pomocnicze -------------------------

  function pobierzJson(url) {
    return fetch(url, { headers: { "Accept": "application/json" }, cache: "no-store" })
      .then(function (r) {
        if (!r.ok) {
          var e = new Error("HTTP " + r.status);
          e.status = r.status;
          throw e;
        }
        return r.json();
      });
  }

  function wyslijJson(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().then(function (j) { return { ok: r.ok, status: r.status, data: j }; },
        function () { return { ok: r.ok, status: r.status, data: null }; });
    });
  }

  // --------------------------- Rendery ---------------------------------

  function renderStatus(data) {
    if (!data) return;
    var el = $("wirtualna-data");
    if (el && data.wirtualna_data) {
      setText(el, formatujDate(data.wirtualna_data));
      el.setAttribute("datetime", String(data.wirtualna_data));
    }
  }

  function renderZapytanie(data) {
    if (!data) return;
    setText($("zapytanie-id"), data.id || ZAP_ID);
    setText($("zapytanie-budowa"), data.budowa || "—");
    setText($("zapytanie-termin"), formatujDate(data.termin));
    setText($("zapytanie-status"), data.status || "—");

    var tb = $("pozycje-tbody");
    wyczysc(tb);
    (data.pozycje || []).forEach(function (p) {
      var tr = document.createElement("tr");
      var tdNr = utworz("td", "col-nr", p.nr);
      var tdOp = utworz("td", null, p.opis);
      var tdIl = utworz("td", "col-liczba", formatujIlosc(p.ilosc));
      var tdJm = utworz("td", "col-jm", p.jm);
      tr.appendChild(tdNr); tr.appendChild(tdOp); tr.appendChild(tdIl); tr.appendChild(tdJm);
      tb.appendChild(tr);
    });

    // Przycisk Wyślij
    var btn = $("btn-wyslij");
    var info = $("wyslij-info");
    if (btn) {
      var status = data.status;
      var wszyscyWyslani = (data.odbiorcy || []).length > 0
        && (data.odbiorcy || []).every(function (o) { return !!o.wyslano; });
      if (status === "SZKIC") {
        btn.disabled = false;
        setText(info, "");
      } else if (status === "WYSYLANIE") {
        btn.disabled = true;
        setText(info, "Wysyłanie w toku…");
      } else if (status === "WYSLANE" || wszyscyWyslani) {
        btn.disabled = true;
        setText(info, "Zapytanie wysłane. Czekamy na odpowiedzi.");
      } else if (status === "ZAMKNIETE") {
        btn.disabled = true;
        setText(info, "Zapytanie zamknięte.");
      } else {
        btn.disabled = false;
      }
    }
  }

  function renderOdbiorcy(data) {
    var tb = $("odbiorcy-tbody");
    if (!tb) return;
    wyczysc(tb);
    (data.odbiorcy || []).forEach(function (o) {
      var tr = document.createElement("tr");
      tr.appendChild(utworz("td", null, o.nazwa || "—"));
      var tdStat = document.createElement("td");
      tdStat.appendChild(statusOdbiorcyPastylka(o));
      tr.appendChild(tdStat);
      tr.appendChild(utworz("td", null, formatujCzas(o.wyslano)));
      tr.appendChild(utworz("td", null, formatujCzas(o.przypomniano)));
      tr.appendChild(utworz("td", null, formatujCzas(o.odpowiedziano)));
      tb.appendChild(tr);
    });
  }

  function renderPorownanie(data) {
    var rank = $("ranking-tbody");
    var niep = $("niepelne-tbody");
    wyczysc(rank);
    wyczysc(niep);
    var wiersze = data.porownanie || [];

    var kompletne = wiersze
      .filter(function (w) { return w.kompletna && w.status === "GOTOWA" && w.miejsce != null; })
      .sort(function (a, b) { return (a.miejsce || 0) - (b.miejsce || 0); });

    var reszta = wiersze.filter(function (w) {
      return !(w.kompletna && w.status === "GOTOWA" && w.miejsce != null);
    });

    if (kompletne.length === 0) {
      var trPusty = document.createElement("tr");
      var td = utworz("td", "pusto", "Brak kompletnych ofert w rankingu.");
      td.setAttribute("colspan", "5");
      trPusty.appendChild(td);
      rank.appendChild(trPusty);
    } else {
      kompletne.forEach(function (w) {
        var tr = document.createElement("tr");
        var tdM = document.createElement("td");
        tdM.className = "col-nr";
        var mSpan = utworz("span", "miejsce" + (w.miejsce === 1 ? " top" : ""), String(w.miejsce));
        tdM.appendChild(mSpan);
        tr.appendChild(tdM);
        tr.appendChild(utworz("td", null, w.nazwa || "—"));
        tr.appendChild(utworz("td", "col-liczba", formatujKwote(w.towar_netto)));
        tr.appendChild(utworz("td", "col-liczba", formatujKwote(w.transport_netto)));
        tr.appendChild(utworz("td", "col-liczba", formatujKwote(w.razem_netto)));
        rank.appendChild(tr);
      });
    }

    if (reszta.length === 0) {
      var trPN = document.createElement("tr");
      var tdP = utworz("td", "pusto", "Brak ofert niepełnych.");
      tdP.setAttribute("colspan", "5");
      trPN.appendChild(tdP);
      niep.appendChild(trPN);
    } else {
      reszta.forEach(function (w) {
        var tr = document.createElement("tr");
        tr.appendChild(utworz("td", null, w.nazwa || "—"));
        var tdS = document.createElement("td");
        tdS.appendChild(statusOfertyPastylka(w.status));
        tr.appendChild(tdS);
        tr.appendChild(utworz("td", "col-liczba",
          (w.towar_netto != null ? formatujKwote(w.towar_netto) : "—")));
        tr.appendChild(utworz("td", "col-liczba",
          (w.transport_netto != null ? formatujKwote(w.transport_netto) : "—")));
        var brakiTxt = Array.isArray(w.powody) && w.powody.length > 0
          ? w.powody.join("; ")
          : (!w.kompletna ? "Dane niepełne" : "—");
        tr.appendChild(utworz("td", null, brakiTxt));
        niep.appendChild(tr);
      });
    }
  }

  function renderDoSprawdzenia(data) {
    var box = $("sprawdz-lista");
    var pusto = $("sprawdz-pusto");
    if (!box) return;

    var oferty = (data.oferty_do_sprawdzenia || []).slice();
    ostatnieOferty = {};
    oferty.forEach(function (o) { ostatnieOferty[o.id] = o; });

    // Usuń starą listę (z wyjątkiem placeholdera)
    Array.prototype.slice.call(box.querySelectorAll(".sprawdz-oferta"))
      .forEach(function (n) { box.removeChild(n); });

    if (oferty.length === 0) {
      if (pusto) pusto.hidden = false;
      return;
    }
    if (pusto) pusto.hidden = true;

    oferty.forEach(function (o) {
      box.appendChild(budujKartuDoSprawdzenia(o, data.pozycje || []));
    });
  }

  function budujKartuDoSprawdzenia(oferta, pozycjeZapytania) {
    var karta = utworz("div", "sprawdz-oferta");
    karta.setAttribute("data-oferta-id", String(oferta.id));

    // Nagłówek
    var naglowek = utworz("div", "sprawdz-oferta-naglowek");
    var tyt = utworz("span", "sprawdz-oferta-tytul");
    setText(tyt, (oferta.dostawca_nazwa || "Oferta") + " — źródło: " + (oferta.zrodlo || "?"));
    naglowek.appendChild(tyt);
    naglowek.appendChild(statusOfertyPastylka(oferta.status));
    karta.appendChild(naglowek);

    // Powody
    if (Array.isArray(oferta.powody) && oferta.powody.length > 0) {
      var ul = utworz("ul", "sprawdz-powody");
      ul.setAttribute("aria-label", "Powody skierowania do sprawdzenia");
      oferta.powody.forEach(function (p) {
        var li = document.createElement("li");
        // XSS: powody to tekst z backendu — i tak textContent
        setText(li, "• " + p);
        ul.appendChild(li);
      });
      karta.appendChild(ul);
    }

    // Układ 2 kolumny
    var grid = utworz("div", "sprawdz-grid");

    // Kolumna lewa: podgląd
    var lewy = utworz("div", "sprawdz-lewy");
    var bar = utworz("div", "sprawdz-lewy-bar");
    bar.appendChild(utworz("span", null,
      "Oryginał: " + (oferta.zalacznik_nazwa || oferta.zrodlo || "treść maila")));
    var btnPodglad = utworz("button", "btn btn-wtor", "Pełny podgląd");
    btnPodglad.type = "button";
    btnPodglad.setAttribute("aria-label", "Otwórz pełny podgląd oryginału w oknie modalnym");
    btnPodglad.addEventListener("click", function () { otworzModal(oferta); });
    bar.appendChild(btnPodglad);
    lewy.appendChild(bar);

    var ramka = utworz("div", "sprawdz-lewy-ramka");
    if (oferta.zrodlo === "PDF" || oferta.zrodlo === "XLSX" || oferta.zrodlo === "SKAN") {
      var iframe = document.createElement("iframe");
      iframe.setAttribute("title", "Podgląd oryginału: " + (oferta.zalacznik_nazwa || ""));
      iframe.src = API_DOKUMENT + "?id=" + encodeURIComponent(oferta.id);
      ramka.appendChild(iframe);
    } else {
      // Treść maila — ZAWSZE jako tekst, nigdy innerHTML (XSS, test T19)
      var tresc = utworz("pre", "sprawdz-lewy-tekst");
      setText(tresc, oferta.tresc_zrodlowa || "(brak treści)");
      ramka.appendChild(tresc);
    }
    lewy.appendChild(ramka);
    grid.appendChild(lewy);

    // Kolumna prawa: dane do poprawy
    var prawy = utworz("div", "sprawdz-prawy");
    prawy.appendChild(budujFormularzPoprawek(oferta, pozycjeZapytania));
    grid.appendChild(prawy);

    karta.appendChild(grid);
    return karta;
  }

  function budujFormularzPoprawek(oferta, pozycjeZapytania) {
    var form = document.createElement("form");
    form.setAttribute("aria-label",
      "Dane oferty do sprawdzenia — " + (oferta.dostawca_nazwa || ""));
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      zatwierdzFormularz(oferta.id, form);
    });

    var tabela = document.createElement("table");
    var thead = document.createElement("thead");
    var trh = document.createElement("tr");
    ["Nr", "Pozycja", "Cena", "Jm", "Typ", "VAT"].forEach(function (naz) {
      trh.appendChild(utworz("th", null, naz));
    });
    thead.appendChild(trh);
    tabela.appendChild(thead);
    var tbody = document.createElement("tbody");

    // Zbuduj mapę pozycji oferty po nr
    var mapOfertyPozycje = {};
    (oferta.pozycje || []).forEach(function (op) { mapOfertyPozycje[op.nr] = op; });

    (pozycjeZapytania || []).forEach(function (pz) {
      var op = mapOfertyPozycje[pz.nr] || {};
      var tr = document.createElement("tr");

      tr.appendChild(utworz("td", null, pz.nr));
      tr.appendChild(utworz("td", null, pz.opis));

      var tdCena = document.createElement("td");
      var inpCena = document.createElement("input");
      inpCena.type = "text";
      inpCena.inputMode = "decimal";
      inpCena.name = "cena_" + pz.nr;
      inpCena.setAttribute("aria-label", "Cena dla pozycji " + pz.nr);
      inpCena.value = op.cena != null ? String(op.cena).replace(".", ",") : "";
      tdCena.appendChild(inpCena);
      tr.appendChild(tdCena);

      var tdJm = document.createElement("td");
      var selJm = document.createElement("select");
      selJm.name = "jm_" + pz.nr;
      selJm.setAttribute("aria-label", "Jednostka miary pozycji " + pz.nr);
      ["t", "kg", "szt"].forEach(function (v) {
        var o = document.createElement("option");
        o.value = v; o.textContent = v;
        if ((op.jm || pz.jm) === v) o.selected = true;
        selJm.appendChild(o);
      });
      tdJm.appendChild(selJm);
      tr.appendChild(tdJm);

      var tdTyp = document.createElement("td");
      var selTyp = document.createElement("select");
      selTyp.name = "typ_" + pz.nr;
      selTyp.setAttribute("aria-label", "Typ ceny pozycji " + pz.nr);
      ["NETTO", "BRUTTO", "NIEZNANY"].forEach(function (v) {
        var o = document.createElement("option");
        o.value = v; o.textContent = v;
        if ((op.typ_ceny || "NIEZNANY") === v) o.selected = true;
        selTyp.appendChild(o);
      });
      tdTyp.appendChild(selTyp);
      tr.appendChild(tdTyp);

      var tdVat = document.createElement("td");
      var inpVat = document.createElement("input");
      inpVat.type = "text";
      inpVat.inputMode = "decimal";
      inpVat.name = "vat_" + pz.nr;
      inpVat.setAttribute("aria-label", "VAT dla pozycji " + pz.nr);
      inpVat.value = op.vat != null ? String(op.vat).replace(".", ",") : "";
      tdVat.appendChild(inpVat);
      tr.appendChild(tdVat);

      tbody.appendChild(tr);
    });

    // Wiersz transportu
    var trTrans = document.createElement("tr");
    trTrans.appendChild(utworz("td", null, "T"));
    trTrans.appendChild(utworz("td", null, "Transport"));
    var tdTK = document.createElement("td");
    var inpTK = document.createElement("input");
    inpTK.type = "text"; inpTK.inputMode = "decimal"; inpTK.name = "transport_kwota";
    inpTK.setAttribute("aria-label", "Kwota transportu");
    inpTK.value = oferta.transport_kwota != null
      ? String(oferta.transport_kwota).replace(".", ",") : "";
    tdTK.appendChild(inpTK);
    trTrans.appendChild(tdTK);
    trTrans.appendChild(utworz("td", null, "—"));
    var tdTT = document.createElement("td");
    var selTT = document.createElement("select");
    selTT.name = "transport_typ";
    selTT.setAttribute("aria-label", "Typ ceny transportu");
    ["NETTO", "BRUTTO", "NIEZNANY"].forEach(function (v) {
      var o = document.createElement("option");
      o.value = v; o.textContent = v;
      if ((oferta.transport_typ || "NIEZNANY") === v) o.selected = true;
      selTT.appendChild(o);
    });
    tdTT.appendChild(selTT);
    trTrans.appendChild(tdTT);
    var tdTV = document.createElement("td");
    var inpTV = document.createElement("input");
    inpTV.type = "text"; inpTV.inputMode = "decimal"; inpTV.name = "transport_vat";
    inpTV.setAttribute("aria-label", "VAT transportu");
    inpTV.value = oferta.transport_vat != null
      ? String(oferta.transport_vat).replace(".", ",") : "";
    tdTV.appendChild(inpTV);
    trTrans.appendChild(tdTV);
    tbody.appendChild(trTrans);

    tabela.appendChild(tbody);
    form.appendChild(tabela);

    // Akcje
    var akcje = utworz("div", "sprawdz-akcje");
    var inpPowod = document.createElement("input");
    inpPowod.type = "text";
    inpPowod.name = "powod";
    inpPowod.className = "sprawdz-powod-input";
    inpPowod.placeholder = "Powód odrzucenia (dla przycisku „Odrzuć”)";
    inpPowod.setAttribute("aria-label", "Powód odrzucenia oferty");
    akcje.appendChild(inpPowod);

    var btnZat = utworz("button", "btn btn-zie", "Zatwierdź");
    btnZat.type = "submit";
    akcje.appendChild(btnZat);

    var btnOdr = utworz("button", "btn btn-czer", "Odrzuć");
    btnOdr.type = "button";
    btnOdr.addEventListener("click", function () { odrzucFormularz(oferta.id, form); });
    akcje.appendChild(btnOdr);

    var info = utworz("span", "info");
    info.setAttribute("aria-live", "polite");
    info.setAttribute("data-rola", "info");
    akcje.appendChild(info);

    form.appendChild(akcje);
    return form;
  }

  function czytajLiczbe(v) {
    if (v == null) return null;
    var s = String(v).trim();
    if (s === "") return null;
    s = s.replace(/\s+/g, "").replace(/,/g, ".");
    var n = Number(s);
    if (isNaN(n)) return null;
    return n;
  }

  function zbierzPoprawki(form) {
    var poprawki = { pozycje: [] };
    // Pozycje
    Array.prototype.slice.call(form.querySelectorAll('input[name^="cena_"]')).forEach(function (inp) {
      var nr = parseInt(inp.name.replace("cena_", ""), 10);
      var cena = czytajLiczbe(inp.value);
      var jmEl  = form.querySelector('select[name="jm_'  + nr + '"]');
      var typEl = form.querySelector('select[name="typ_' + nr + '"]');
      var vatEl = form.querySelector('input[name="vat_'  + nr + '"]');
      poprawki.pozycje.push({
        nr: nr,
        cena: cena,
        jm: jmEl ? jmEl.value : null,
        typ_ceny: typEl ? typEl.value : null,
        vat: vatEl ? czytajLiczbe(vatEl.value) : null
      });
    });
    var tk = form.querySelector('input[name="transport_kwota"]');
    var tt = form.querySelector('select[name="transport_typ"]');
    var tv = form.querySelector('input[name="transport_vat"]');
    poprawki.transport_kwota = tk ? czytajLiczbe(tk.value) : null;
    poprawki.transport_typ   = tt ? tt.value : null;
    poprawki.transport_vat   = tv ? czytajLiczbe(tv.value) : null;
    return poprawki;
  }

  function infoFormularza(form, text, blad) {
    var el = form.querySelector('[data-rola="info"]');
    if (!el) return;
    el.className = "info" + (blad ? " blad" : "");
    setText(el, text || "");
  }

  function zatwierdzFormularz(id, form) {
    var poprawki = zbierzPoprawki(form);
    infoFormularza(form, "Zapisywanie…", false);
    zatwierdzOferte(id, poprawki).then(function (res) {
      if (res.ok) {
        infoFormularza(form, "Zatwierdzono.", false);
        pobierzDane();
      } else if (res.status === 409) {
        infoFormularza(form, "Już zatwierdzona lub zamknięta (409).", true);
      } else {
        infoFormularza(form, "Błąd zapisu (" + res.status + ").", true);
      }
    }, function () {
      infoFormularza(form, "Błąd sieci.", true);
    });
  }

  function odrzucFormularz(id, form) {
    var inp = form.querySelector('input[name="powod"]');
    var powod = inp ? inp.value.trim() : "";
    if (!powod) {
      infoFormularza(form, "Podaj powód odrzucenia.", true);
      if (inp) inp.focus();
      return;
    }
    infoFormularza(form, "Odrzucanie…", false);
    wyslijJson(API_ODRZUC, { id: id, powod: powod }).then(function (res) {
      if (res.ok) {
        infoFormularza(form, "Odrzucono.", false);
        pobierzDane();
      } else if (res.status === 409) {
        infoFormularza(form, "Już rozstrzygnięta (409).", true);
      } else {
        infoFormularza(form, "Błąd (" + res.status + ").", true);
      }
    }, function () {
      infoFormularza(form, "Błąd sieci.", true);
    });
  }

  function zatwierdzOferte(id, poprawki) {
    return wyslijJson(API_ZATWIERDZ, { id: id, poprawki: poprawki });
  }

  function renderDziennik(data) {
    var tb = $("zdarzenia-tbody");
    if (tb) {
      wyczysc(tb);
      var dziennik = (data.dziennik || []).slice(0, 20);
      if (dziennik.length === 0) {
        var tr = document.createElement("tr");
        var td = utworz("td", "pusto", "Brak zdarzeń.");
        td.setAttribute("colspan", "4");
        tr.appendChild(td);
        tb.appendChild(tr);
      } else {
        dziennik.forEach(function (z) {
          var tr = document.createElement("tr");
          tr.appendChild(utworz("td", "col-czas", formatujCzas(z.czas)));
          tr.appendChild(utworz("td", null, z.workflow || "—"));
          tr.appendChild(utworz("td", "poziom-" + (z.poziom || "INFO"), z.poziom || "INFO"));
          tr.appendChild(utworz("td", null, z.opis || ""));
          tb.appendChild(tr);
        });
      }
    }

    var lista = $("niedopasowane-lista");
    var pusto = $("niedopasowane-pusto");
    if (lista) {
      Array.prototype.slice.call(lista.querySelectorAll(".niedopasowana-poz"))
        .forEach(function (n) { lista.removeChild(n); });
      var nd = data.niedopasowane || [];
      if (nd.length === 0) {
        if (pusto) pusto.hidden = false;
      } else {
        if (pusto) pusto.hidden = true;
        nd.forEach(function (w) {
          var poz = utworz("div", "niedopasowana-poz");
          var meta = utworz("div", "niedopasowana-meta");
          meta.appendChild(utworz("span", null,
            "Od: " + (w.nadawca || "—")));
          meta.appendChild(utworz("span", null,
            "Temat: " + (w.temat || "—")));
          meta.appendChild(utworz("span", null,
            "Otrzymano: " + formatujCzas(w.otrzymano)));
          poz.appendChild(meta);
          // XSS: treść maila wyłącznie jako tekst (test T19)
          var pre = utworz("pre", "niedopasowana-tresc");
          setText(pre, w.tresc || "(brak treści)");
          poz.appendChild(pre);
          lista.appendChild(poz);
        });
      }
    }
  }

  // --------------------------- Modal ----------------------------------

  function otworzModal(oferta) {
    var modal = $("modal");
    var iframe = $("modal-iframe");
    var tytul = $("modal-tytul");
    if (!modal || !iframe) return;
    otwartyDokumentId = oferta.id;
    setText(tytul, "Oryginał: " + (oferta.dostawca_nazwa || "") +
      (oferta.zalacznik_nazwa ? " — " + oferta.zalacznik_nazwa : ""));
    if (oferta.zrodlo === "PDF" || oferta.zrodlo === "XLSX" || oferta.zrodlo === "SKAN") {
      iframe.src = API_DOKUMENT + "?id=" + encodeURIComponent(oferta.id);
    } else {
      // Treść maila w iframie jako "data:" z czystym tekstem byłaby niebezpieczna
      // Zamiast tego pokazujemy pre-tekst w nowym oknie modala via srcdoc z escape
      var escaped = String(oferta.tresc_zrodlowa || "(brak treści)")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
      iframe.removeAttribute("src");
      iframe.setAttribute("srcdoc",
        "<!doctype html><meta charset=\"utf-8\"><style>body{font:14px ui-monospace,Consolas,monospace;" +
        "padding:16px;white-space:pre-wrap;word-wrap:break-word;color:#1a1a1a;background:#fff}</style>" +
        "<body>" + escaped + "</body>");
    }
    modal.hidden = false;
    var btnZam = $("modal-zamknij");
    if (btnZam) btnZam.focus();
  }

  function zamknijModal() {
    var modal = $("modal");
    var iframe = $("modal-iframe");
    if (modal) modal.hidden = true;
    if (iframe) {
      iframe.removeAttribute("srcdoc");
      iframe.src = "about:blank";
    }
    otwartyDokumentId = null;
  }

  // --------------------------- Akcje ----------------------------------

  function wyslijZapytanie() {
    var btn = $("btn-wyslij");
    var info = $("wyslij-info");
    if (btn) btn.disabled = true;
    setText(info, "Wysyłanie…");
    wyslijJson(API_WYSLIJ, { id: ZAP_ID }).then(function (res) {
      if (res.ok) {
        setText(info, "Wysyłka uruchomiona.");
      } else if (res.status === 409) {
        setText(info, "Zapytanie już wysłane lub w toku (409).");
      } else {
        setText(info, "Błąd wysyłki (" + res.status + ").");
        if (btn) btn.disabled = false;
      }
      pobierzDane();
    }, function () {
      setText(info, "Błąd sieci.");
      if (btn) btn.disabled = false;
    });
  }

  function nastepnyDzien() {
    var btn = $("btn-nastepny-dzien");
    if (btn) btn.disabled = true;
    wyslijJson(API_NAST_DZIEN, {}).then(function () {
      if (btn) btn.disabled = false;
      pobierzDane();
    }, function () {
      if (btn) btn.disabled = false;
    });
  }

  function reset() {
    var btn = $("btn-reset");
    if (!window.confirm("Zresetować całe demo do stanu początkowego?")) return;
    if (btn) btn.disabled = true;
    wyslijJson(API_RESET, {}).then(function () {
      if (btn) btn.disabled = false;
      pobierzDane();
    }, function () {
      if (btn) btn.disabled = false;
    });
  }

  // --------------------------- Pobieranie i init -----------------------

  function pobierzDane() {
    var p1 = pobierzJson(API_SZCZEGOLY).catch(function () { return null; });
    var p2 = pobierzJson(API_STATUS).catch(function () { return null; });
    return Promise.all([p1, p2]).then(function (r) {
      var szczegoly = r[0];
      var status = r[1];
      if (status) renderStatus(status);
      if (szczegoly) {
        renderZapytanie(szczegoly);
        renderOdbiorcy(szczegoly);
        renderPorownanie(szczegoly);
        renderDoSprawdzenia(szczegoly);
        renderDziennik(szczegoly);
      }
      var ost = $("ostatnie-odswiezenie");
      if (ost) setText(ost, "Odświeżono: " + formatujCzas(new Date().toISOString()));
    });
  }

  function init() {
    // Guziki
    var bW = $("btn-wyslij");
    if (bW) bW.addEventListener("click", wyslijZapytanie);
    var bN = $("btn-nastepny-dzien");
    if (bN) bN.addEventListener("click", nastepnyDzien);
    var bR = $("btn-reset");
    if (bR) bR.addEventListener("click", reset);
    var bZ = $("modal-zamknij");
    if (bZ) bZ.addEventListener("click", zamknijModal);

    // Klawiatura: Esc zamyka modal
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" || e.keyCode === 27) {
        var modal = $("modal");
        if (modal && !modal.hidden) {
          e.preventDefault();
          zamknijModal();
        }
      }
    });

    // Modal: klik w tło zamyka
    var modal = $("modal");
    if (modal) {
      modal.addEventListener("click", function (e) {
        if (e.target === modal) zamknijModal();
      });
    }

    // Start
    pobierzDane();
    window.setInterval(pobierzDane, ODSWIEZ_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  // Eksport tylko dla testów manualnych w konsoli
  window.ZbieraczDemo = {
    formatujKwote: formatujKwote,
    formatujIlosc: formatujIlosc,
    pobierzDane: pobierzDane
  };
})();
