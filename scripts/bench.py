"""Measure redirect speed: python scripts/bench.py URL [seconds] [connections]

URL is a full short link, e.g. http://localhost:8000/yt. Uses only the
standard library. Run it against your own server only.
"""

import asyncio
import statistics
import sys
import time
from urllib.parse import urlsplit


async def worker(host, port, request, stop_at, times):
    reader, writer = await asyncio.open_connection(host, port)
    while time.perf_counter() < stop_at:
        start = time.perf_counter()
        writer.write(request)
        head = await reader.readuntil(b"\r\n\r\n")
        times.append(time.perf_counter() - start)
        if b" 307 " not in head.split(b"\r\n", 1)[0]:
            raise SystemExit(f"Expected a 307 redirect, got: {head[:200]!r}")
    writer.close()


async def main(url, seconds=10, connections=50):
    parts = urlsplit(url)
    request = f"GET {parts.path} HTTP/1.1\r\nHost: {parts.netloc}\r\n\r\n".encode()
    times = []
    start = time.perf_counter()
    args = (parts.hostname, parts.port or 80, request, start + seconds, times)
    await asyncio.gather(*(worker(*args) for _ in range(connections)))
    elapsed = time.perf_counter() - start

    cuts = statistics.quantiles(times, n=100)
    print(
        f"{len(times)} redirects, {len(times) / elapsed:.0f}/s, "
        f"p50 {cuts[49] * 1000:.1f} ms, p95 {cuts[94] * 1000:.1f} ms"
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1], *map(int, sys.argv[2:])))
