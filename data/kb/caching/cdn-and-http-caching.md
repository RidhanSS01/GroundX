---
domain: caching
topic: cdn-and-http-caching
title: "CDN and HTTP Caching"
level: intermediate
tags: [cdn, http-caching, cache-control, etag, last-modified, edge-caching, cache-busting]
related: [caching/cache-invalidation, caching/caching-strategies, caching/cache-patterns]
references:
  - https://en.wikipedia.org/wiki/Content_delivery_network
reviewed: false
last_reviewed: null
---

# CDN and HTTP Caching

## Caching at the Network Edge

Application-level caching (Redis, Memcached) reduces database load. But there is an entire caching layer that sits even closer to the user: HTTP caching. This includes browser caches, shared proxy caches, and CDN edge servers distributed around the world. When configured correctly, HTTP caching can serve responses without the request ever reaching your application server.

HTTP caching is governed by standardized headers that tell browsers and intermediaries whether a response can be cached, for how long, and how to validate it. Understanding these headers is essential for web performance.

## The HTTP Cache Model

HTTP caching has two fundamental mechanisms:

1. **Freshness:** Determines whether a cached response can be used without contacting the server. If the response is "fresh," the cache serves it directly. If it is "stale," the cache must revalidate with the server.

2. **Validation:** When a cached response is stale, the cache can ask the server whether the response is still valid. If it is, the server returns a lightweight "304 Not Modified" response, and the cache reuses the stored response body. This saves bandwidth and server processing.

## Cache-Control Header

`Cache-Control` is the primary HTTP header for controlling caching behavior. It appears in responses (and sometimes requests) and contains one or more directives.

**Key directives for responses:**

```http
# Cache for 1 hour in any cache (browser, CDN, proxy)
Cache-Control: public, max-age=3600

# Cache only in the browser, not in shared caches (CDN, proxy)
Cache-Control: private, max-age=3600

# Do not cache at all
Cache-Control: no-store

# Cache, but always revalidate with the server before using
Cache-Control: no-cache

# Cache for 1 day, but CDN can cache for 1 week
Cache-Control: public, max-age=86400, s-maxage=604800

# Allow stale responses for up to 60 seconds while revalidating in background
Cache-Control: public, max-age=300, stale-while-revalidate=60

# Allow stale responses for up to 1 hour if the origin is unreachable
Cache-Control: public, max-age=300, stale-if-error=3600

# Immutable: the resource will never change at this URL (used with cache busting)
Cache-Control: public, max-age=31536000, immutable
```

**Common confusion: `no-cache` vs `no-store`:**
- `no-cache` allows caching but requires revalidation on every use. The cache stores the response but always checks with the server before serving it.
- `no-store` prohibits caching entirely. The response must not be stored by any cache. Use this for sensitive data (financial information, personal data).

**`private` vs `public`:**
- `public` allows any cache (including CDN edge servers and shared proxies) to store the response.
- `private` restricts caching to the end user's browser. Use this for responses that are personalized to a specific user (e.g., responses that include the user's name, account balance, or session-specific data).

**`max-age` vs `s-maxage`:**
- `max-age` sets the freshness lifetime for all caches.
- `s-maxage` overrides `max-age` for shared caches (CDNs, proxies) but not for browsers. This lets you cache in CDNs for longer than in browsers.

## ETag (Entity Tag)

An ETag is an opaque identifier assigned by the server to a specific version of a resource. When the resource changes, the ETag changes.

**How it works:**

1. The server includes an `ETag` header in the response:
   ```http
   HTTP/1.1 200 OK
   ETag: "a1b2c3d4"
   Cache-Control: no-cache
   Content-Type: application/json

   {"name": "Alice", "email": "alice@example.com"}
   ```

2. On the next request, the client sends the stored ETag in an `If-None-Match` header:
   ```http
   GET /api/user/1 HTTP/1.1
   If-None-Match: "a1b2c3d4"
   ```

3. If the resource has not changed, the server returns a `304 Not Modified` with no body:
   ```http
   HTTP/1.1 304 Not Modified
   ETag: "a1b2c3d4"
   ```

4. If the resource has changed, the server returns the full response with a new ETag.

**Strong vs. weak ETags:**
- **Strong ETag** (e.g., `"a1b2c3d4"`): The resource is byte-for-byte identical. Suitable for byte-range requests.
- **Weak ETag** (e.g., `W/"a1b2c3d4"`): The resource is semantically equivalent but may differ in formatting. Suitable when minor formatting changes (whitespace, ordering) should not trigger a re-download.

**Generating ETags:**
- Hash the response body: `ETag: "sha256:abc123..."`. Accurate but requires computing the hash on every response.
- Use a version number or database timestamp: `ETag: "v42"` or `ETag: "1697500000"`. Cheaper to compute but requires tracking versions.

## Last-Modified

`Last-Modified` is an older validation mechanism. The server includes the timestamp of when the resource was last changed.

```http
HTTP/1.1 200 OK
Last-Modified: Tue, 15 Oct 2024 10:30:00 GMT
Cache-Control: max-age=300
```

On revalidation, the client sends:
```http
GET /api/products/42 HTTP/1.1
If-Modified-Since: Tue, 15 Oct 2024 10:30:00 GMT
```

If the resource has not been modified since that timestamp, the server returns `304 Not Modified`.

**ETag vs. Last-Modified:**
- ETags are more precise (they can distinguish changes within the same second).
- Last-Modified is simpler to implement if you already track modification timestamps.
- When both are present, the ETag takes precedence for validation.
- Use ETag when your data can change multiple times per second or when you generate content dynamically. Use Last-Modified when you have a reliable modification timestamp.

## CDN Edge Caching

A CDN (Content Delivery Network) is a network of geographically distributed servers (edge servers or PoPs -- Points of Presence) that cache content close to users. When a user in Tokyo requests a resource, the CDN serves it from a nearby edge server rather than from your origin server in Virginia.

**How CDN caching works:**

1. User requests a resource through the CDN (e.g., `cdn.example.com/image.png`).
2. The CDN edge server checks its cache. On a hit, it serves the cached response immediately.
3. On a miss, the edge server forwards the request to the origin server, caches the response, and serves it to the user.
4. Subsequent requests from the same region are served from the edge cache.

**CDN cache control:** CDNs respect the `Cache-Control` header from your origin. You can also configure CDN-specific caching rules:

```http
# Origin response: cache in browser for 5 min, in CDN for 1 day
Cache-Control: public, max-age=300, s-maxage=86400

# CDN-specific headers (varies by provider)
# Cloudflare:
CDN-Cache-Control: max-age=86400
# Akamai:
Edge-Control: max-age=86400
```

**What to cache at the edge:**
- Static assets: JavaScript, CSS, images, fonts, videos. These change infrequently and benefit enormously from edge caching.
- API responses: Read-heavy, non-personalized API responses (product listings, search results) can be cached with appropriate TTLs.
- HTML pages: For public pages (landing pages, blog posts), edge caching eliminates origin load entirely.

**What NOT to cache at the edge:**
- Personalized responses (user-specific data, shopping carts).
- Responses with `Set-Cookie` headers (most CDNs strip these or refuse to cache).
- Real-time data (live scores, stock prices).

## Cache Busting

Cache busting ensures that when you deploy a new version of a resource, users get the new version instead of a stale cached copy. The standard technique is to include a version identifier in the resource URL.

**Filename hashing (recommended):**
Build tools (Webpack, Vite, esbuild) append a content hash to filenames:
```html
<!-- Before build -->
<script src="/app.js"></script>

<!-- After build: hash changes when content changes -->
<script src="/app.a1b2c3d4.js"></script>
```

Because the URL changes when the content changes, browsers and CDNs treat it as a completely new resource. You can set an aggressive cache policy on hashed files:

```http
# Hashed files: cache forever (the URL changes on any content change)
Cache-Control: public, max-age=31536000, immutable
```

The `immutable` directive tells browsers not to revalidate even on a hard refresh, since the URL guarantees the content has not changed.

**Query string versioning (less reliable):**
```html
<script src="/app.js?v=1.2.3"></script>
```

Some CDNs and proxies ignore query strings when caching, which makes this approach unreliable. Filename hashing is preferred.

**HTML file caching:** The HTML file itself (which references the hashed assets) should have a short cache lifetime or use `no-cache`:
```http
# HTML pages: always revalidate to pick up new asset references
Cache-Control: no-cache
```

This ensures that when you deploy new hashed assets, users fetch the updated HTML that references them.

## Origin Shield

An origin shield is an additional CDN cache layer between the edge servers and your origin. Instead of every edge server independently contacting your origin on a cache miss, all edge servers route their misses through a single shield location.

```
User --> Edge (Tokyo) ----\
User --> Edge (London) ----+--> Shield (Virginia) --> Origin (Virginia)
User --> Edge (Sydney) ---/
```

**Benefits:**
- Reduces origin load. Instead of N edge servers each causing a miss, only the shield causes a miss. Subsequent edge misses are served from the shield's cache.
- Protects against cache stampedes at the origin level.
- Increases effective cache hit ratio because the shield serves a larger population of requests.

**Trade-off:** Adds one more network hop on a cache miss (edge to shield to origin instead of edge to origin). For latency-sensitive applications, this extra hop may be unacceptable.

**When to use it:** Origin shield is most valuable when your origin is expensive to reach or compute-intensive, and you have many edge locations. Most major CDN providers (Cloudflare, CloudFront, Fastly) offer origin shield as a configuration option.

## Putting It Together: A Caching Strategy for a Web Application

A practical HTTP caching configuration for a modern web application:

```
# Static assets with content hashes (JS, CSS, images, fonts)
/assets/*     Cache-Control: public, max-age=31536000, immutable

# HTML pages (entry points that reference hashed assets)
/             Cache-Control: no-cache
/about        Cache-Control: no-cache

# Public API responses (product listings, search results)
/api/products Cache-Control: public, max-age=60, s-maxage=300, stale-while-revalidate=60

# Private API responses (user-specific data)
/api/me       Cache-Control: private, no-cache

# Truly dynamic data (real-time)
/api/live     Cache-Control: no-store
```

**Server configuration example (Nginx):**
```nginx
server {
    # Hashed static assets: cache forever
    location /assets/ {
        add_header Cache-Control "public, max-age=31536000, immutable";
    }

    # HTML: always revalidate
    location / {
        add_header Cache-Control "no-cache";
        # Add ETag for efficient revalidation
        etag on;
    }

    # API: short cache with CDN extension
    location /api/public/ {
        add_header Cache-Control "public, max-age=60, s-maxage=300";
        add_header Vary "Accept-Encoding";
    }

    # Private API: browser-only cache with revalidation
    location /api/private/ {
        add_header Cache-Control "private, no-cache";
        etag on;
    }
}
```

## The Vary Header

The `Vary` header tells caches that the response varies based on certain request headers. Without it, a CDN might serve a gzip-compressed response to a client that does not support gzip, or serve an English response to a French-speaking user.

```http
# Response varies by encoding (gzip vs. br vs. identity)
Vary: Accept-Encoding

# Response varies by language
Vary: Accept-Language

# Response varies by both (each unique combination is cached separately)
Vary: Accept-Encoding, Accept-Language
```

**Warning:** `Vary: *` effectively disables caching (every request is considered unique). Avoid it. Similarly, `Vary: Cookie` creates a separate cache entry per cookie value, which usually means per user -- effectively disabling shared caching.

## Common Mistakes

1. **Setting `Cache-Control: no-cache` when you mean `no-store`.** `no-cache` still caches the response; it just revalidates every time. If the data is sensitive, use `no-store`.

2. **Forgetting `Vary: Accept-Encoding`.** Without it, a CDN may serve a Brotli-compressed response to a client that only supports gzip.

3. **Long `max-age` without cache busting.** If you set `max-age=31536000` on `/app.js` and deploy a new version, users with the old cached version will not see the update until the cache expires (up to a year).

4. **Caching responses with `Set-Cookie`.** Most CDNs strip `Set-Cookie` from cached responses or refuse to cache them, but intermediate proxies may not. Ensure personalized responses are marked `private`.

5. **Not testing cache behavior.** Use `curl -I` to inspect response headers, browser DevTools to verify cache behavior, and CDN analytics to monitor hit rates.

```bash
# Inspect caching headers
curl -I https://example.com/api/products

# Check if a resource is served from cache (look for age, x-cache headers)
curl -sI https://cdn.example.com/image.png | grep -i -E "cache-control|age|x-cache|etag"
```
