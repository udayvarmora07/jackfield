# Notices for the data embedded in `rankb.bin`

`rankb.bin` (SHA-256
`a27d168afac871ef72090715ab759f0784f3c48af2110d0a2c94d98aad733537`,
4,882,661 bytes) packs the frozen rankB tables with
`tools/pack_data.py`. It contains two kinds of derived data, under two
licences. This notice must reach every user of a build that embeds it.

## 1. Vector table and vocabulary — MIT, with C4 attribution

The 15,000 × 256 int8 token-vector table and its 29,528-token
vocabulary are derived from **MinishLab/potion-base-8M** (Model2Vec
static embeddings, distilled from `baai/bge-base-en-v1.5`), a model
trained from data built on **C4**. The model weights are MIT-licensed;
the teacher model is MIT-licensed; the Model2Vec code is MIT-licensed
(Copyright © 2024 Thomas van Dongen). C4 is licensed under the
**ODC Attribution License 1.0 (ODC-BY)**; the attribution required by
ODC-BY is this paragraph: training data for the upstream model was
built from C4, a dataset by Allen Institute for AI, licensed under
ODC-BY 1.0.

MIT License text (model weights and Model2Vec code):

> MIT License
>
> Copyright (c) 2024 Thomas van Dongen
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## 2. Reference word statistics — PSF License 2.0

`ref_terms.txt` / `ref_idf.bin` / `ref_meta.json` in the blob are word
statistics (document frequencies turned into idf values, and mean
field lengths) computed over CPython standard-library sources and
CPython documentation text. Both corpora are Python Software
Foundation material under the **PSF License Agreement version 2**
(PSF-2.0). The derived statistics are a derivative work; the PSF
notice and a brief summary of the change are retained here: the
change is tokenising the texts, counting document frequencies, and
storing `ln(1 + (D − df + 0.5)/(df + 0.5))` per term — no source text
is shipped.

PSF License Agreement version 2 (operative text):

> PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2
>
> 1. This LICENSE AGREEMENT is between the Python Software Foundation
> ("PSF"), and the Individual or Organization ("Licensee") accessing and
> otherwise using this software ("Python") in source or binary form and
> its associated documentation.
>
> 2. Subject to the terms and conditions of this License Agreement, PSF hereby
> grants Licensee a nonexclusive, royalty-free, world-wide license to reproduce,
> analyze, test, perform and/or display publicly, prepare derivative works,
> distribute, and otherwise use Python alone or in any derivative version,
> provided, however, that PSF's License Agreement and PSF's notice of copyright,
> i.e., "Copyright (c) 2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008, 2009, 2010,
> 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023 Python Software Foundation;
> All Rights Reserved" are retained in Python alone or in any derivative version
> prepared by Licensee.
>
> 3. In the event Licensee prepares a derivative work that is based on
> or incorporates Python or any part thereof, and wants to make
> the derivative work available to others as provided herein, then
> Licensee hereby agrees to include in any such work a brief summary of
> the changes made to Python.
>
> 4. PSF is making Python available to Licensee on an "AS IS"
> basis.  PSF MAKES NO REPRESENTATIONS OR WARRANTIES, EXPRESS OR
> IMPLIED.  BY WAY OF EXAMPLE, BUT NOT LIMITATION, PSF MAKES NO AND
> DISCLAIMS ANY REPRESENTATION OR WARRANTY OF MERCHANTABILITY OR FITNESS
> FOR ANY PARTICULAR PURPOSE OR THAT THE USE OF PYTHON WILL NOT
> INFRINGE ANY THIRD PARTY RIGHTS.
>
> 5. PSF SHALL NOT BE LIABLE TO LICENSEE OR ANY OTHER USERS OF PYTHON
> FOR ANY INCIDENTAL, SPECIAL, OR CONSEQUENTIAL DAMAGES OR LOSS AS
> A RESULT OF MODIFYING, DISTRIBUTING, OR OTHERWISE USING PYTHON,
> OR ANY DERIVATIVE THEREOF, EVEN IF ADVISED OF THE POSSIBILITY THEREOF.
>
> 6. This License Agreement will automatically terminate upon a material
> breach of its terms and conditions.
>
> 7. Nothing in this License Agreement shall be deemed to create any
> relationship of agency, partnership, or joint venture between PSF and
> Licensee.  This License Agreement does not grant permission to use PSF
> trademarks or trade name in a trademark sense to endorse or promote
> products or services of Licensee, or any third party.
>
> 8. By copying, installing or otherwise using Python, Licensee
> agrees to be bound by the terms and conditions of this License
> Agreement.

## 3. What the Python package must ship

The blob is embedded in the `sneck-pick` binary with `include_bytes!`,
and the binary ships only inside the platform wheels. For these
notices to reach users, the Python package (sdist and every platform
wheel) must also ship this file's texts, for example by:

- including a copy of this `NOTICE.md` as package data in the wheel
  and the sdist (e.g. under the picker's package-data directory), and
  asserting its presence with `check_package_data.py`; and/or
- registering the MIT and PSF texts as wheel/sdist licence files in
  the distribution metadata.

Shipping the binary alone, without the notice texts, is not enough.

## 4. Input hashes (recorded by `tools/pack_data.py`)

| Input (`index_data/`) | Bytes | SHA-256 |
|---|---|---|
| `vocab.txt` | 219,690 | `1394523a67ddd404a825428018c0582a6998bcfa044ecbcbf1f4d71adb94c61c` |
| `vec.bin` | 3,840,000 | `9b761e7eccd1627ce65ee25af71074a8ed7fcb37e17f76298903569be49d9017` |
| `vec_scales.bin` | 60,000 | `980098c008bf2db461a6903139b9852cf2992fb42d2dbfcddd6fe5a9db0247db` |
| `ref_terms.txt` | 233,439 | `b522cb114e25736906f95a9bf311299ccf24b3917b1d0573058497f26f59581d` |
| `ref_idf.bin` | 116,816 | `4388dab1dccab21cb0c812ed6996eaa7778314a8352aba2a1174bfe5d65afc84` |
| `ref_meta.json` | 133 | `24da6ecb591a187d4b1f9ba606059f7d663632fa0fcab870b6d44f54757fa7d8` |
| `meta.json` | — | `d3925a7e5235f364ae4c60b32ae2446f0d7e9e548e572afd117c3905c0394860` |

Re-running `pack_data.py` on the same inputs reproduces `rankb.bin`
byte for byte (same SHA-256 as above).
