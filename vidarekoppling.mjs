// platsuppslag.fly.dev: platsuppslaget och testbänken ligger nu i navet (navet-api.fly.dev). Den här lilla
// servern skickar gamla adresser vidare, så att länkar och klienter fortsätter fungera utan att något
// sökindex behöver laddas här:
//   /api/…        → navet-api.fly.dev/api/… (samma sökväg och frågesträng; /api/places och /api/health finns där)
//   allt annat    → navet-api.fly.dev/platsuppslag/ (testbänken)
//   /healthz      → 200 (Flys hälsokontroll)
import http from "node:http";

const NAVET = (process.env.NAVET || "https://navet-api.fly.dev").replace(/\/$/, "");
const PORT = Number(process.env.PORT) || 8080;

http.createServer((req, res) => {
  const url = new URL(req.url, "http://x");
  if (url.pathname === "/healthz") { res.writeHead(200, { "content-type": "text/plain" }); return res.end("ok"); }
  // 308 behåller metod och kropp; CORS-huvudet gör att webbläsare följer omdirigeringen från andra sidor
  const api = url.pathname.startsWith("/api/");
  res.writeHead(api ? 308 : 301, {
    location: api ? NAVET + url.pathname + url.search : `${NAVET}/platsuppslag/${url.search}`,
    "access-control-allow-origin": "*", "cache-control": "public, max-age=3600",
  });
  res.end();
}).listen(PORT, () => console.log(`Vidarekoppling till ${NAVET} på :${PORT}`));
