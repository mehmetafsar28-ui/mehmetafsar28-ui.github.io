const bul = s => document.querySelector(s);
const veri = id => JSON.parse(document.getElementById(id)?.textContent || "[]");

// Maskotun gözleri fareyi izler
const bebek = bul(".bebek");
if (bebek && matchMedia("(hover:hover) and (prefers-reduced-motion:no-preference)").matches) {
  addEventListener("pointermove", e => {
    const k = bebek.ownerSVGElement.getBoundingClientRect();
    const x = e.clientX - (k.left + k.width / 2), y = e.clientY - (k.top + k.height * .75);
    const u = Math.hypot(x, y) || 1, g = Math.min(42, u / 6);
    bebek.style.transform = `translate(${x / u * g}px,${y / u * g}px)`;
  }, { passive: true });
}

// Rastgele video
const rastgele = bul("#rastgele"), kimlikler = rastgele ? veri("kimlikler") : [];
if (kimlikler.length) {
  rastgele.hidden = false;
  rastgele.onclick = () => { location.href = `/video/${kimlikler[Math.floor(Math.random() * kimlikler.length)]}/`; };
}

// Sıradaki yayın: geçmiş saatler kendiliğinden düşer, liste bitince bölüm gizlenir
const yayin = bul("#yayin");
if (yayin) {
  const liste = veri("takvim").map(y => {
    const saatli = y.zaman.includes("T"); // saati belli olmayan yayın gün sonuna kadar listede kalır
    return { ...y, saatli, t: new Date(saatli ? y.zaman : y.zaman + "T23:59:59+03:00") };
  }).sort((a, b) => a.t - b.t);
  const yaz = (t, secenek) => new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", ...secenek }).format(t);
  const gunSaat = ({ t, saatli }) => yaz(t, { day: "numeric", month: "long", weekday: "long" })
    + (saatli ? ", " + yaz(t, { hour: "2-digit", minute: "2-digit" }).replace(":", ".") : "");
  let onceki;
  const yenile = () => {
    const gelecek = liste.filter(y => y.t > Date.now()), ilk = gelecek[0];
    yayin.hidden = !ilk;
    if (!ilk) return;
    if (onceki !== ilk) {
      onceki = ilk;
      bul(".ne-zaman").textContent = gunSaat(ilk);
      bul(".sonrakiler").replaceChildren(...gelecek.slice(1, 4).map(y => {
        const li = document.createElement("li"), b = document.createElement("b");
        b.textContent = gunSaat(y);
        li.append(b, y.tur);
        return li;
      }));
    }
    if (!ilk.saatli) { bul(".kalan").textContent = ilk.tur; return; }
    const sn = Math.max(0, Math.floor((ilk.t - Date.now()) / 1000));
    const g = Math.floor(sn / 86400), s = Math.floor(sn % 86400 / 3600), d = Math.floor(sn % 3600 / 60);
    bul(".kalan").textContent = `${ilk.tur}, ${g ? g + " gün " : ""}${g || s ? s + " saat " : ""}${d} dakika ${sn % 60} saniye sonra`;
  };
  yenile();
  setInterval(yenile, 1000);
}

// Arama ve tür seçimi
const suz = bul(".suz");
if (suz) {
  const sade = s => s.toLocaleLowerCase("tr").normalize("NFD").replace(/\p{M}/gu, "").replaceAll("ı", "i").replace(/[’']/g, "");
  const ogeler = [...document.querySelectorAll("#liste li")].map(li => ({ li, tur: li.dataset.tur, metin: sade(li.dataset.ara) }));
  const p = new URLSearchParams(location.search);
  const alan = suz.elements.ara, secim = suz.elements.tur;
  alan.value = p.get("ara") || "";
  if (["uzun", "kisa"].includes(p.get("tur"))) secim.value = p.get("tur");
  const uygula = () => {
    const kelimeler = sade(alan.value).split(/\s+/).filter(Boolean), tur = secim.value;
    let n = 0;
    for (const o of ogeler) {
      const uygun = (!tur || o.tur === tur) && kelimeler.every(k => o.metin.includes(k));
      o.li.hidden = !uygun;
      n += uygun;
    }
    bul("#sonuc").textContent = n ? `${n} video` : "Bu aramaya uyan video yok. Daha kısa bir kelime dene.";
    const y = new URLSearchParams();
    if (alan.value.trim()) y.set("ara", alan.value.trim());
    if (tur) y.set("tur", tur);
    history.replaceState(null, "", String(y) ? "?" + y : location.pathname);
  };
  suz.addEventListener("input", uygula);
  suz.addEventListener("submit", e => e.preventDefault());
  uygula();
}

// Oynatıcı yalnızca tıklanınca yüklenir
// YouTube'da bulunmayan kapak boyu 404 ya da 120x90'lık gri yer tutucu döner: o zaman her videoda olan hqdefault'a dön.
const kapakDuzelt = e => {
  const r = e.target;
  if (r.tagName === "IMG" && r.srcset && (e.type === "error" || r.naturalWidth === 120)) r.removeAttribute("srcset");
};
document.addEventListener("error", kapakDuzelt, true);
document.addEventListener("load", kapakDuzelt, true);

const oynatici = bul(".oynatici");
// Kapağa basınca yalnız YouTube oynatıcısı yüklenir; video, oynatıcının kendi oynat düğmesiyle başlar.
// Otomatik oynatma kullanılmaz (V1.2 kararı). YouTube'un yerleşik oynatıcı kurallarına uygun yol: ziyaretçi oynat düğmesine kendisi basar.
oynatici?.querySelector("a").addEventListener("click", e => {
  if (e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  const f = document.createElement("iframe");
  f.src = `https://www.youtube-nocookie.com/embed/${oynatici.dataset.id}?playsinline=1&rel=0`;
  f.title = bul("h1").textContent;
  f.allow = "encrypted-media; picture-in-picture; fullscreen";
  f.referrerPolicy = "strict-origin-when-cross-origin";
  oynatici.replaceChildren(f);
  const ipucu = bul(".ipucu");
  if (ipucu) ipucu.hidden = false;
  f.focus();
});
