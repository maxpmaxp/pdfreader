``THIRD-PARTY-NOTICES`` is now part of the wheel as well (``dist-info/licenses``) and lists the Adobe Glyph
List and ZapfDingbats glyph names; it no longer reproduces the licenses of packages that are only
installed as dependencies. The package metadata carries the license as an SPDX expression when it is
built with setuptools 77 or newer. ``scripts/verify_dist.sh`` fails when a distribution lacks ``LICENSE``
or ``THIRD-PARTY-NOTICES``
