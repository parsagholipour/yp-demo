# Your Playmat homepage demos

- [Current homepage](https://parsagholipour.github.io/yp-demo/)
- [Hero version 2](https://parsagholipour.github.io/yp-demo/v2/): the upload is printed on a playmat, card sleeves and a deck box
- [Hero version 3](https://parsagholipour.github.io/yp-demo/v3/): version 2, then all three products together with a line of text
- [Staging concept](https://parsagholipour.github.io/yp-demo/staging/)
- [Blog post: How to Choose the Right Custom Mousepad](https://parsagholipour.github.io/yp-demo/blog/how-to-choose-the-right-custom-mousepad/)
- [The same post in the standard blog template](https://parsagholipour.github.io/yp-demo/blog/how-to-choose-the-right-custom-mousepad-standard/), with its body as [plain HTML](blog/how-to-choose-the-right-custom-mousepad-standard/article.html) for the Shopify blog editor

GitHub Pages serves the static HTML and shared assets from the root of `main`. Both homepage previews include the homepage controls and use the live store for shopping and subscriptions. Product data is a snapshot. Both versions of the blog post show prices from 24 December 2026. Currency conversions use the [European Central Bank reference rates](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) from 11 December 2026.

The hero animation on the current homepage is rendered in Blender. [`blender/build.py`](blender/build.py) builds the whole scene, [`blender/hero-upload.blend`](blender/hero-upload.blend) is the same scene saved for opening in Blender, and [`blender/render.sh`](blender/render.sh) renders it and writes the videos and stills to `img/home-hero/upload-*`.

The desktop hero layers [the smoke loop](img/home-hero/studio-smoke.mp4) behind the playmat. [The smoke module](assets/hero-smoke.js) follows the playmat's pause control and skips the video on mobile and with reduced motion. When rebuilding the static demo, keep the `mountHeroSmoke` effect in the playmat component and the `.print-hero__smoke` styles in `index.html`.

`v2/` and `v3/` hold only the files that differ from the current homepage; everything else, including the images and the smoke module, is loaded from the root. The line of text in version 3 is in both `v3/index.html` and `v3/assets/current-*.js`, and [`v3/assets/hero-message.js`](v3/assets/hero-message.js) sets when it shows. Their Blender files are not in this repository.

To preview locally, serve the parent directory of this checkout with `python3 -m http.server 8000 --bind 127.0.0.1` and open [the demo](http://127.0.0.1:8000/yp-demo/).
