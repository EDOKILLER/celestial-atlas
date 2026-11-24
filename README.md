# Celestial Atlas

*Browse ~13,000 deep-sky objects with a colour photo each — offline* — original Italian name: «Atlante Celeste»

An offline atlas of galaxies, nebulae and clusters. It builds a local database of NGC, IC and Messier objects (OpenNGC, included) plus Sharpless, Barnard, Lynds and van den Bergh nebulae, then downloads a colour photo for each (Pan-STARRS, DSS2 colour or DSS). You can browse, filter and pick objects, and send them to [FITS Archive Search](https://github.com/EDOKILLER/fits-archive-search) to look for real FITS data. Its database is also used by Celestial Atom and Milky Way 3D.

## Features

* ≈13,400 NGC/IC/Messier objects offline, more catalogues from HEASARC or VizieR
* 800-pixel colour photos with adjusted colours and contrast; download can be paused and resumed (~2.5 GB)
* *Test network services* and *Check downloaded photos* tools
* Executable for Ubuntu and Windows 11

> **Language note.** The interface is in **Italian** (large, adjustable text); plots, PDF/PNG cards and scientific output are in **English**. Code comments are in Italian. The original Italian guide is [`LEGGIMI.txt`](LEGGIMI.txt).

**Version:** 1.4 (2026-10-31). **Status:** Stable: 1.4 built, self-test and diagnostics passed.

## Quick start

Requirements: Python 3.10+ (tested with Python 3.14 on Ubuntu) with `tkinter` (Ubuntu: `sudo apt install python3-tk`).

```bash
git clone https://github.com/EDOKILLER/celestial-atlas.git
cd celestial-atlas
python3 -m pip install -r requirements.txt

python3 atlante_celeste.py --autotest
python3 atlante_celeste.py --diagnostica   # tests the photo and catalogue services from your network
python3 atlante_celeste.py        # opens the window
```

### Standalone executable

`bash crea_eseguibile_ubuntu.sh` builds a single-file executable with PyInstaller in a temporary virtual environment, runs the self-test, and adds the program with its icon to the application menu and the desktop (first time on GNOME: right-click → *Allow launching*). On Windows 11 install Python from python.org (tick *Add python.exe to PATH*) and double-click `crea_eseguibile_windows.bat`.

The build scripts were written for the author's machine: check the paths at the top before running them.

## Data sources and acknowledgements

Data are downloaded at run time from public services. If you publish results, please follow their acknowledgement policies:

* [Pan-STARRS1 surveys (via MAST)](https://outerspace.stsci.edu/display/PANSTARRS/)
* [NASA/GSFC SkyView virtual observatory](https://skyview.gsfc.nasa.gov/)
* [Digitized Sky Survey (STScI and ESO servers)](https://archive.stsci.edu/cgi-bin/dss_form)
* [NASA High Energy Astrophysics Science Archive Research Center](https://heasarc.gsfc.nasa.gov/)
* [VizieR catalogue service, CDS, Strasbourg (the Harvard mirror is used)](https://vizier.cds.unistra.fr/)

The file `openngc_compatto.csv` is a compact copy of [OpenNGC](https://github.com/mattiaverga/OpenNGC) by Mattia Verga, licensed under CC BY-SA 4.0 (see `OpenNGC_licenza_CC-BY-SA-4.0.txt`); it keeps that licence, not the BSD licence of the code.

This project is independent and not endorsed by any of these institutions.

## License

Code: [BSD 3-Clause](LICENSE) © 2026 Edoardo Battistel. You can use, modify and redistribute it, also commercially, as long as you keep the copyright notice; the author's name may not be used to promote derived works without permission. If you use it in research, see [`CITATION.cff`](CITATION.cff).

---
Part of a series of astronomy programs by Edoardo Battistel — see also [X-rays from Black Holes](https://github.com/EDOKILLER/x-rays-from-black-holes) and the other repositories on [this profile](https://github.com/EDOKILLER?tab=repositories).
