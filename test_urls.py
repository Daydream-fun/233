import asyncio
import aiohttp

async def test_urls():
    urls = [
        ("Deribit", "https://datasets.deribit.com/options/"),
        ("DefiLlama", "https://api.llama.fi/stablecoins"),
        ("CoinGecko", "https://api.coingecko.com/api/v3/ping"),
    ]
    async with aiohttp.ClientSession() as session:
        for name, url in urls:
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    body = await resp.text()
                    print(f"{name}: status={resp.status}, body_preview={body[:200]}")
            except Exception as e:
                print(f"{name}: FAILED - {e}")

asyncio.run(test_urls())