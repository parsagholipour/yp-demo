# Your Playmat homepage demos

- [Current homepage](https://parsagholipour.github.io/yp-demo/)
- [Staging concept](https://parsagholipour.github.io/yp-demo/staging/)
- [Blog post: How to Choose the Right Custom Mousepad](https://parsagholipour.github.io/yp-demo/blog/how-to-choose-the-right-custom-mousepad/)
- [The same post in the standard blog template](https://parsagholipour.github.io/yp-demo/blog/how-to-choose-the-right-custom-mousepad-standard/), with its body as [plain HTML](blog/how-to-choose-the-right-custom-mousepad-standard/article.html) for the Shopify blog editor

GitHub Pages serves the static HTML and shared assets from the root of `main`. Both homepage previews include the homepage controls and use the live store for shopping and subscriptions. Product data is a snapshot. Both versions of the blog post show prices and ratings from 24 December 2026. Currency conversions use the [European Central Bank reference rates](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) from 11 December 2026.

To preview locally, serve the parent directory of this checkout with `python3 -m http.server 8000 --bind 127.0.0.1` and open [the demo](http://127.0.0.1:8000/yp-demo/).
