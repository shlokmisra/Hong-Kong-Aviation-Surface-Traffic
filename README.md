# VHHH surface-movement web page

Static page for the ADS-B study of surface movement at Hong Kong International Airport (OpenSky data, 1–5 December 2026).
Author: Shlok Misra, PhD student, The Hong Kong Polytechnic University.

## Folder layout

```
generate_website.py   builds index.html
index.html            the page (generated)
figures/              the 8 original figures, unchanged
data/                 3 CSV files used to build the tables
.nojekyll             tells GitHub Pages to serve the folder as-is
```

## Run it (Windows example)

1. Put this folder somewhere, e.g. `C:\Users\shlok\vhhh_website\`.
2. Open a terminal there and run:

   ```
   cd C:\Users\shlok\vhhh_website
   python generate_website.py
   ```

   The script first checks that all 8 figure files and 3 CSV files exist, and stops with a list of any that are missing.
   Then it writes `index.html`.
3. Double-click `index.html`.

If your files sit in another folder (for example Downloads, with names like `vhhh_stop_hotspots (1).html`), copy them in automatically:

```
python generate_website.py --import-from C:\Users\shlok\Downloads
```

`python generate_website.py --check` only checks the files. Python 3.8+ is needed; no packages to install.
In a Jupyter notebook: `%run generate_website.py`.

## Figures

| No. | File | Type |
|---|---|---|
| 1 | `vhhh_animated_replay.html` | Leaflet replay |
| 2 | `Gate_Grouping.jpeg` | image |
| 3 | `vhhh_stop_hotspots.html` | Leaflet map |
| 4 | `vhhh_hotspot_lorenz_pareto.html` | Plotly |
| 5 | `vhhh_rot_ret_utilization.html` | Plotly |
| 6 | `vhhh_gate_zone_runway_matrix.html` | Plotly |
| 7 | `vhhh_queueing_curves.html` | Plotly |
| 8 | `vhhh_queueing_curves_norm.html` | Plotly |

The figures are referenced as `figures/<name>`, so the page works from a local folder and from GitHub Pages.
Figures 1 and 3 load map tiles from the internet, and the page loads fonts from Google Fonts.
To add a figure, add a row to `FIGURES` in the script and a token (`{{IFRAME:key:height}}`, `{{PLOTLY:key}}` or `{{IMG:key}}`) in `PAGE_TEMPLATE`.

## Publish with GitHub Pages

1. Create a GitHub repository and upload everything in this folder (`index.html`, `figures/`, `data/`, `.nojekyll`, the script).
   The figure files total about 25 MB; each is under GitHub's 100 MB file limit.
2. Repository **Settings → Pages → Build and deployment**: Source = *Deploy from a branch*, Branch = `main`, folder `/ (root)`.
3. After a minute the site is at `https://<your-username>.github.io/<repository>/`.
