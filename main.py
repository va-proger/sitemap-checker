#!/usr/bin/env python3
import requests
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
import argparse
import random
import time
from collections import Counter
from datetime import datetime

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:122.0) Gecko/20100101 Firefox/122.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; rv:120.0) Gecko/20100101 Firefox/120.0",
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Mobile Safari/537.36",
]

HEADERS_BASE = {
    "User-Agent": "",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Connection": "close",
    "From": "comly.tech",
    "Referer": "https://comly.ru/bot-checker",
}


class SitemapChecker:
    def __init__(self, domain: str, timeout: int = 15, max_workers: int = 10, retries: int = 2):
        self.domain = domain.strip().rstrip("/")
        self.sitemap_url = f"https://{self.domain}/sitemap.xml"
        self.timeout = timeout
        self.max_workers = max_workers
        self.retries = retries
        self.results = []
        self.stats = Counter()
        self.headers = HEADERS_BASE.copy()
        ua = random.choice(USER_AGENTS)
        self.headers["User-Agent"] = (
            f"{ua} | Comly Sitemap State Checker Bot (bot for page state monitoring via sitemap)"
        )

    def get_urls_from_sitemap(self, sitemap_url):
        urls = []
        try:
            resp = requests.get(sitemap_url, timeout=self.timeout, headers=self.headers)
            resp.raise_for_status()
        except Exception as e:
            print(f"❌ Ошибка загрузки карты: {sitemap_url} — {e}")
            return urls

        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError:
            print(f"⚠️ Ошибка парсинга XML: {sitemap_url}")
            return urls

        tag = root.tag.lower()
        if tag.endswith("sitemapindex"):
            for sm in root.findall(".//{*}loc"):
                sub_url = sm.text.strip()
                abs_url = urljoin(sitemap_url, sub_url)
                print(f"📂 Вложенная карта: {abs_url}")
                urls.extend(self.get_urls_from_sitemap(abs_url))
        elif tag.endswith("urlset"):
            for url in root.findall(".//{*}loc"):
                urls.append(url.text.strip())
        return urls

    def check_status(self, url):
        for attempt in range(self.retries + 1):
            try:
                r = requests.head(url, allow_redirects=True, timeout=self.timeout, headers=self.headers)
                return url, r.status_code
            except requests.exceptions.ReadTimeout:
                print(f"⏱️ Таймаут ({attempt + 1}/{self.retries}) — {url}")
                time.sleep(1)
            except Exception as e:
                return url, f"error: {e}"
        return url, "error: timeout"

    def run(self):
        print(f"\n🕵️‍♂️ Comly Sitemap State Checker Bot — checking {self.domain}")
        urls = self.get_urls_from_sitemap(self.sitemap_url)
        print(f"✅ Найдено {len(urls)} URL. Проверяем статусы...\n")

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            for url, status in executor.map(self.check_status, urls):
                self.results.append((url, status))
                self.stats[str(status)] += 1
                print(f"{status} — {url}")

        self.save_results()
        self.save_errors()
        self.save_stats()
        self.print_stats()

    def save_results(self):
        filename = f"{self.domain}.csv"
        with open(filename, "w", encoding="utf-8") as f:
            f.write("status,url\n")
            for url, status in self.results:
                f.write(f"{status},{url}\n")

    def save_errors(self):
        errors = [(url, status) for url, status in self.results if str(status) != "200"]
        if not errors:
            return
        filename = f"{self.domain}.errors.log"
        with open(filename, "w", encoding="utf-8") as f:
            for url, status in errors:
                f.write(f"{status} — {url}\n")
        print(f"⚠️ Найдено {len(errors)} проблемных страниц — {filename}")

    def save_stats(self):
        filename = f"{self.domain}.stats.log"
        total = sum(self.stats.values())
        errors = total - self.stats.get("200", 0)
        error_percent = (errors / total * 100) if total else 0
        with open(filename, "w", encoding="utf-8") as f:
            f.write(f"📊 Статистика проверки ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})\n")
            f.write(f"Домен: {self.domain}\n")
            f.write(f"Всего страниц: {total}\n\n")
            for code, count in sorted(self.stats.items()):
                f.write(f"{code}: {count}\n")
            f.write(f"\nОшибок (не 200): {errors} ({error_percent:.2f}%)\n")
        print(f"📊 Статистика сохранена в {filename}")

    def print_stats(self):
        total = sum(self.stats.values())
        if not total:
            print(f"⚠️ Нет данных для {self.domain}")
            return
        errors = total - self.stats.get("200", 0)
        error_percent = (errors / total * 100)
        print("\n📈 РЕЗЮМЕ:")
        for code in ["200", "301", "404", "500"]:
            if code in self.stats:
                print(f"  {code}: {self.stats[code]}")
        print(f"\nВсего: {total} | Ошибок: {errors} ({error_percent:.2f}%)\n")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Comly Sitemap State Checker Bot — проверка состояния страниц через карту сайта"
    )
    parser.add_argument(
        "--domains",
        required=True,
        help="Список доменов через запятую, например: academ18.ru,mercoded.ru",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    domains = [d.strip() for d in args.domains.split(",") if d.strip()]

    if not domains:
        print("❌ Не указаны домены.")
        return

    for domain in domains:
        checker = SitemapChecker(domain)
        checker.run()


if __name__ == "__main__":
    main()
