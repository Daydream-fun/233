import asyncio
import hashlib
import re
import time
from typing import Any, Dict, List, Optional, Set

import aiohttp
import structlog

from src.infrastructure.redis_bus import IRedisStateBus

logger = structlog.get_logger(__name__)

_DEFAULT_RSS_FEEDS: List[Dict[str, str]] = [
    {"name": "fomc", "url": "https://www.federalreserve.gov/feeds/press_monetary.xml", "category": "fomc"},
    {"name": "sec_news", "url": "https://www.sec.gov/cgi-bin/browse.cgi?action=getRSS&company=&type=&dateb=&owner=include&count=40&search_text=&output=atom", "category": "sec"},
]

_DEFAULT_URLS: List[Dict[str, str]] = [
    {"name": "fomc_minutes", "url": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", "category": "fomc"},
    {"name": "sec_cryptocurrency", "url": "https://www.sec.gov/spotlight/cryptocurrency.shtml", "category": "sec"},
]

_KEYWORD_PATTERNS = {
    "fomc": re.compile(r"(interest rate|federal funds|monetary policy|fomc|quantitative easing|tapering)", re.IGNORECASE),
    "sec": re.compile(r"(bitcoin|ethereum|cryptocurrency|digital asset|exchange traded|etf)", re.IGNORECASE),
    "developer": re.compile(r"(core dev|bitcoin dev|protocol upgrade|taproot|lightning|segwit|bip)", re.IGNORECASE),
    "geopolitical": re.compile(r"(sanction|war|conflict|regulation|ban|crackdown|embargo)", re.IGNORECASE),
}


class TextCrawler:

    def __init__(
        self,
        redis_bus: IRedisStateBus,
        rss_feeds: Optional[List[Dict[str, str]]] = None,
        url_list: Optional[List[Dict[str, str]]] = None,
        crawl_timeout_seconds: int = 30,
        max_crawl_time_seconds: int = 300,
        redis_queue_key: str = "nlp:parse:queue",
    ) -> None:
        self._redis_bus = redis_bus
        self._rss_feeds = rss_feeds or _DEFAULT_RSS_FEEDS
        self._url_list = url_list or _DEFAULT_URLS
        self._crawl_timeout = crawl_timeout_seconds
        self._max_crawl_time = max_crawl_time_seconds
        self._redis_queue_key = redis_queue_key
        self._session: Optional[aiohttp.ClientSession] = None
        self._seen_hashes: Set[str] = set()
        self._max_seen_hashes = 10000

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": "AVV2TradeBot/1.0 (research)"},
            )
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    def _content_hash(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def _is_duplicate(self, text: str) -> bool:
        h = self._content_hash(text)
        if h in self._seen_hashes:
            return True
        self._seen_hashes.add(h)
        if len(self._seen_hashes) > self._max_seen_hashes:
            self._seen_hashes = set(list(self._seen_hashes)[len(self._seen_hashes) // 2:])
        return False

    def _classify_text(self, text: str) -> str:
        scores: Dict[str, int] = {}
        for category, pattern in _KEYWORD_PATTERNS.items():
            matches = pattern.findall(text)
            scores[category] = len(matches)
        if not scores or max(scores.values()) == 0:
            return "unknown"
        return max(scores, key=scores.get)

    async def _fetch_url(self, url: str, timeout: int = 30) -> Optional[str]:
        session = await self._ensure_session()
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=timeout),
                ssl=False,
            ) as resp:
                if resp.status == 200:
                    return await resp.text()
                logger.debug("crawler.http_non_200", url=url, status=resp.status)
                return None
        except asyncio.TimeoutError:
            logger.warning("crawler.fetch_timeout", url=url)
            return None
        except Exception as exc:
            logger.warning("crawler.fetch_error", url=url, error=str(exc))
            return None

    def _parse_rss_items(self, xml_text: str, feed_category: str) -> List[Dict[str, Any]]:
        items = []
        entry_pattern = re.compile(r"<item>(.*?)</item>", re.DOTALL)
        title_pattern = re.compile(r"<title><!\[CDATA\[(.*?)\]\]></title>|<title>(.*?)</title>", re.DOTALL)
        link_pattern = re.compile(r"<link>(.*?)</link>", re.DOTALL)
        desc_pattern = re.compile(r"<description><!\[CDATA\[(.*?)\]\]></description>|<description>(.*?)</description>", re.DOTALL)

        for match in entry_pattern.finditer(xml_text):
            block = match.group(1)
            title_m = title_pattern.search(block)
            link_m = link_pattern.search(block)
            desc_m = desc_pattern.search(block)

            title = ""
            if title_m:
                title = (title_m.group(1) or title_m.group(2) or "").strip()
            link = link_m.group(1).strip() if link_m else ""
            desc = ""
            if desc_m:
                desc = (desc_m.group(1) or desc_m.group(2) or "").strip()

            combined = f"{title} {desc}"
            if combined.strip():
                items.append({
                    "title": title,
                    "link": link,
                    "content": combined,
                    "category": feed_category,
                })
        return items

    async def _process_feed(self, feed: Dict[str, str]) -> List[Dict[str, Any]]:
        xml = await self._fetch_url(feed["url"], timeout=self._crawl_timeout)
        if xml is None:
            return []
        return self._parse_rss_items(xml, feed.get("category", "unknown"))

    async def _process_url(self, url_entry: Dict[str, str]) -> List[Dict[str, Any]]:
        html = await self._fetch_url(url_entry["url"], timeout=self._crawl_timeout)
        if html is None:
            return []
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) < 50:
            return []
        return [{
            "title": url_entry.get("name", ""),
            "link": url_entry["url"],
            "content": text[:5000],
            "category": url_entry.get("category", "unknown"),
        }]

    def _enqueue_text(self, item: Dict[str, Any]) -> None:
        content = item.get("content", "")
        if not content or self._is_duplicate(content):
            return
        category = item.get("category", self._classify_text(content))
        payload = {
            "title": item.get("title", ""),
            "link": item.get("link", ""),
            "content": content,
            "category": category,
            "crawled_at": time.time(),
        }
        try:
            self._redis_bus.publish(self._redis_queue_key, payload)
            logger.debug("crawler.enqueued", category=category, title=payload["title"][:50])
        except Exception as exc:
            logger.error("crawler.redis_enqueue_failed", error=str(exc))

    async def crawl_all(self) -> int:
        try:
            feed_tasks = [self._process_feed(feed) for feed in self._rss_feeds]
            url_tasks = [self._process_url(url_entry) for url_entry in self._url_list]

            all_tasks = feed_tasks + url_tasks
            results = await asyncio.wait_for(
                asyncio.gather(*all_tasks, return_exceptions=True),
                timeout=self._max_crawl_time,
            )

            enqueued = 0
            for result in results:
                if isinstance(result, Exception):
                    logger.warning("crawler.task_error", error=str(result))
                    continue
                if isinstance(result, list):
                    for item in result:
                        try:
                            self._enqueue_text(item)
                            enqueued += 1
                        except Exception:
                            pass

            logger.info("crawler.crawl_complete", enqueued=enqueued)
            return enqueued
        except asyncio.TimeoutError:
            logger.error("crawler.crawl_timeout", max_time=self._max_crawl_time)
            return 0
        except Exception as exc:
            logger.error("crawler.crawl_failed", error=str(exc))
            return 0