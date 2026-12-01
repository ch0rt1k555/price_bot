// Cloudflare Worker: пересылает запросы бота на api.telegram.org
// 1) Замените СЕКРЕТ на свою случайную строку (буквы и цифры, 20+ символов)
// 2) Тот же секрет добавьте в TELEGRAM_API_URL в .env бота
const SECRET = "СЕКРЕТ_ЗАМЕНИТЕ";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const prefix = "/" + SECRET + "/";
    if (!url.pathname.startsWith(prefix)) {
      return new Response("Not found", { status: 404 });
    }
    url.pathname = "/" + url.pathname.slice(prefix.length);
    url.hostname = "api.telegram.org";
    url.protocol = "https:";
    url.port = "";
    return fetch(new Request(url.toString(), request));
  },
};
