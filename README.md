# Lithophane Generator

**Turn any photo into a 3D-printable lithophane, entirely on your own computer.**

A lithophane is a thin plate that looks like a blank, textured slab until you hold it up to a light. Then the picture appears. Thin areas let light through and show as highlights, and thick areas block it and show as shadows.

Lithophane Generator reads an image, works out the right thickness for every point, and writes a clean, watertight **STL** or **3MF** file that you can open in your slicer and print. It comes with a **desktop app with a live 3D preview** and a **command-line tool** for scripting and batch jobs.

![LithoGen desktop app](lithogen/resources/md/preview.png)

---

## Why use it?

- **Private and offline:** Your photos never leave your machine. Online lithophane makers upload your pictures to someone else's server, and this tool does not.
- **Ready to slice:** The mesh is checked for holes and non-manifold edges before it is saved, so it goes straight into the slicer of your preference without a repair pass.
- **Prints that look right:** The default tone curve models how light actually fades through plastic (the Beer–Lambert law). Mid-tones come out as mid-tones, instead of the muddy shadows you get from a plain linear mapping.
- **See it before you print:** The GUI shows the plate in 3D, lit from behind, so you can adjust it before you spend hours printing.
- **Fast:** A 60 × 42 mm plate takes well under a second. The tool also estimates the volume and weight in PLA.

## What you can make

| Project                                                               | How                                                        |
|-----------------------------------------------------------------------|------------------------------------------------------------|
| **Photo panels** for a window or a lamp                               | Flat plate with a border: `--border 3`                     |
| **Curved lithophanes** that stay evenly lit at the edges              | `--curve-radius 120`                                       |
| **Night-light and lamp shades**                                       | Curved plate, large radius, thin minimum                   |
| **Logo keychains and badges** shaped like the design, not a rectangle | `--cutout`                                                 |
| **Gifts and memorials** from family photos                            | Default settings, with `--denoise` for old or grainy scans |
| **Your own models** with a logo engraved, embossed or cut through     | GUI, Logo tab, **Apply to a model**                        |

## Features

**Image to plate**
- Accepts JPG, PNG, BMP, TIFF, WebP and most other common formats
- Set the size by width, height or longest side in mm, with an adjustable sampling pitch for finer or coarser detail
- Set the thinnest point (highlights) and the thickest point (shadows)
- Three tone curves: `beer` (light-accurate, the default), `linear` and `gamma`

**Image tuning**
- Auto-levelling, contrast, brightness and gamma
- Denoise for grainy photos, sharpen for crisp edges, and Gaussian smoothing
- Invert, for negatives or front-lit plates
- Mirror, for printing face-down on the bed

**Geometry**
- Flat border for stiffness and a clean frame
- Curved plates bent around a cylinder of any radius
- Cut-out mode for logos: removes a white or coloured background and drops small specks, as a flat extrusion or with the tone relief kept
- Adaptive triangulation that follows the surface for smoother detail

**Output**
- Binary STL, or 3MF (much smaller files)
- A triangle budget that automatically coarsens the mesh to keep files manageable
- Watertight check, with a plate-size, volume and weight report
- Thickness-map preview and a dry-run mode for trying settings quickly

## Download

**No Python needed.** A ready-to-run Windows version is available on the [latest release](https://github.com/MekaElectronics/Lithophane-Generator/releases/latest) page:

1. Download `LithoGen-<version>-Windows.zip` under **Assets**.
2. Unzip it anywhere, for example to your Desktop.
3. Open the `LithoGen` folder and run **`LithoGen.exe`**.

It includes the full desktop app and the command-line tool (`lithogen-cli.exe`), and like everything else here it runs entirely offline. Windows may warn about an unknown publisher the first time, because the app is not code-signed: click **More info**, then **Run anyway**.

## Running from source

If you have Python, you can run the latest code directly:

```bash
git clone https://github.com/MekaElectronics/Lithophane-Generator.git
cd Lithophane-Generator
pip install -r requirements.txt

# Desktop app
python gui.py

# Or straight from the command line
python LithoGen.py photo.jpg
```

That writes `Output.stl`: a 100 mm plate, 0.6 mm at its thinnest and 3.0 mm at its thickest, ready to slice.

## Using the desktop app

```bash
python gui.py
```

Open an image, pick the **Lithophane** tab for photo plates or the **Logo** tab for cut-out designs, adjust the settings and watch the 3D preview update. You can move the light, change the plate's opacity and rotate the model to judge the result the way it will look when backlit. Hover over or click the **i** next to any setting to see what it does. Export to STL or 3MF when you are happy with it.

## Logos on your own models

Got a phone stand, a box or a sign you modelled yourself? The Logo tab can put the logo straight onto it:

1. Open the logo image and switch to the **Logo** tab.
2. Under **Apply to a model**, load your model (STL, watertight).
3. Click the face where the logo goes. It sits flat on that face, the right way round, shown in amber.
4. Choose **Engrave** (cut in), **Emboss** (raised) or **Cut through** (a window through the wall), and adjust the depth, rotation and offset.
5. Press **Apply**, check the result, then **Save as...** for one printable STL or 3MF.

The logo goes on flat faces. If the face under it is not flat, or the logo runs off the edge, the status bar warns you. From Python, `lithogen.stamp_logo()` does the same thing.

Here is a demo:
<p align="center">
  <img src="lithogen/resources/md/preview_logo.gif" width="600" />
</p>

## Using the command line

```bash
python LithoGen.py <image> [options]
```

Common recipes:

```bash
# 100 mm plate with the defaults
python LithoGen.py photo.jpg

# 150 mm tall, finer detail, saved as a compact 3MF
python LithoGen.py photo.jpg -o photo.3mf --height 150 -p 0.15

# Framed and gently curved, so the edges stay lit
python LithoGen.py photo.jpg --border 3 --curve-radius 120

# Check the thickness map without writing a file
python LithoGen.py photo.jpg --preview --dry-run

# Logo keychain: background removed, flat 3 mm extrusion, 40 mm wide
python LithoGen.py logo.png --cutout -s 40 -M 3

# Logo on a blue background instead of white
python LithoGen.py logo.png --cutout --bg-color "#1e90ff"

# Old, grainy scan
python LithoGen.py scan.jpg --denoise 1.5 --contrast 1.2
```

Every run prints a short report:

```
plate      60.0 x 42.4 x 3.00 mm
samples    301 x 213  (pitch 0.2 mm)
thickness  0.60 - 3.00 mm (beer curve)
mesh       130,272 triangles, 65,138 vertices
check      watertight, 0 boundary / 0 non-manifold edges
volume     5.14 cm3 (~6.4 g in PLA)
elapsed    0.17 s
```

<details>
<summary><b>All options</b></summary>

| Option                                    | Default        | What it does                                                      |
|-------------------------------------------|----------------|-------------------------------------------------------------------|
| `-o, --output`                            | `Output.stl`   | Output file; the extension (`.stl` / `.3mf`) picks the format     |
| `-f, --format`                            |                | Force `stl` or `3mf`                                              |
| `-p, --pitch`                             | `0.2`          | Sample spacing in mm (smaller means more detail and bigger files) |
| `-W, --width` / `-H, --height`            |                | Plate width or height in mm                                       |
| `-s, --size`                              | `100`          | Longest side in mm, when width and height are not set             |
| `-m, --min`                               | `0.6`          | Thinnest point (highlights), in mm                                |
| `-M, --max`                               | `3.0`          | Thickest point (shadows), in mm                                   |
| `-c, --curve`                             | `beer`         | Tone curve: `beer`, `linear`, `gamma`                             |
| `--mu`                                    | `1.2`          | Filament attenuation (1/mm) for the `beer` curve                  |
| `--curve-gamma`                           | `2.2`          | Exponent for the `gamma` curve                                    |
| `-g, --smooth`                            | `0`            | Gaussian smoothing sigma                                          |
| `--denoise`                               |                | Blur before resizing, for noisy photos                            |
| `--sharpen` / `--sharpen-radius`          | `0.35` / `1.2` | Unsharp mask after resampling                                     |
| `--contrast` / `--brightness` / `--gamma` |                | Tone adjustments                                                  |
| `--no-autolevel` / `--level-clip`         | `0.5 99.5`     | Turn off histogram stretching, or change its percentiles          |
| `--filter`                                | `lanczos`      | Resampling filter                                                 |
| `-i, --invert`                            |                | Invert the tones                                                  |
| `--mirror`                                |                | Mirror horizontally                                               |
| `--cutout`                                |                | Remove the background (logos, keychains)                          |
| `--bg-threshold`                          | `0.9`          | Brightness above which a pixel counts as background               |
| `--bg-color` / `--bg-tolerance`           | / `0.12`       | Cut on a background colour instead of brightness                  |
| `--relief`                                |                | Keep the tone relief in a cut-out                                 |
| `--min-island`                            | `1.0`          | Drop leftover specks smaller than this (mm²)                      |
| `-b, --border` / `--border-thickness`     |                | Flat rim width and thickness, in mm                               |
| `--curve-radius`                          |                | Bend around a cylinder (mm); too tight for the width is refused   |
| `--back-segments`                         | auto           | Segments across the back of a curved plate                        |
| `--no-adaptive-diagonals`                 |                | Always split quads the same way                                   |
| `--max-triangles`                         |                | Triangle budget (`0` disables it)                                 |
| `--preview` / `--preview-save`            |                | Show or save the thickness map (needs matplotlib)                 |
| `--no-validate`                           |                | Skip the watertight check                                         |
| `--dry-run`                               |                | Do everything except write the file                               |
| `-q, --quiet`                             |                | Only report errors                                                |

Run `python LithoGen.py --help` for the full descriptions.
</details>

## Using it from Python

The engine is a regular Python package, so you can use it in your own scripts:

```python
from lithogen import generate

result = generate("photo.jpg", "photo.3mf", longest_mm=120, border_mm=3, curve_radius=150)
print(result)  # LithophaneResult(120.0 x ... mm, ... triangles, output_path='photo.3mf')
```

Pass `None` as the output path to get the mesh and thickness map without writing a file.

## Printing tips

- **Stand the plate upright** on the bed (portrait or landscape edge down) for the finest detail, or print it flat and face-down with `--mirror`.
- **Use white or natural PLA** at **100 % infill**, and a 0.12–0.16 mm layer height for the smoothest gradients.
- **Backlight it** with a warm LED panel or a window. Darker filament needs a lower `--max` or a higher `--mu`.
- If highlights look washed out, raise `--min`. If shadows are not dark enough, raise `--max`.

## How it works

```
image ─► greyscale & auto-level ─► resize to plate size ─► tone tweaks
      ─► tone → thickness (Beer–Lambert) ─► border / cut-out ─► mesh (+ optional curve)
      ─► watertight check ─► STL / 3MF
```

The Beer–Lambert curve chooses each thickness so that the light coming through the plate falls off in proportion to the original pixel's brightness. The printed picture therefore keeps the tonal balance of the photo.

## Requirements

- Python 3.9 or newer (developed on 3.14)
- `numpy`, `scipy`, `Pillow`: the core engine
- `PyQt5`, `vtk`: the desktop app
- `matplotlib`: `--preview` only
- `manifold3d`: putting a logo on your own model

`pip install -r requirements.txt` installs all of them.

## Building the app yourself

The downloadable version is built with PyInstaller. To build it from source:

```bash
pip install -r requirements.txt pyinstaller
python pack/build.py
```

The app and a zip of it land in `pack/dist/`. A build runs only on the system it was made on, so build on Windows for Windows, and so on.

## Project layout

```
LithoGen.py          command-line entry point
gui.py               desktop app (PyQt5 + VTK)
lithogen/            the engine: imaging, tone curves, geometry, STL/3MF writers
lithogen_tutorial/   notebook walking through the approach, with a sample image
pack/                build script and PyInstaller spec for the standalone app
ReleaseNotes.html    version history
```

## Release notes

See [ReleaseNotes.html](ReleaseNotes.html) for the version history. The current version is **1.2.0**.

## Contributing

Issues and pull requests are welcome, from bug reports and print photos to new features. This is an ongoing project, and I hope it helps fellow 3D-printing enthusiasts !

## License

Released under the **GNU General Public License v3.0**. See [LICENSE](LICENSE).
