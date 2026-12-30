# License and dependency review

The proposed license for the standalone candidate is [Apache License 2.0](../LICENSE), an [OSI-approved license](https://opensource.org/license/apache-2.0). The file was compared byte-for-byte with the [Apache Software Foundation text](https://www.apache.org/licenses/LICENSE-2.0.txt). The project declares `Apache-2.0` in package metadata and includes a [NOTICE](../NOTICE). Retain the applicable license and attribution material when redistributing or modifying this work.

## Distribution boundary

The wheel and single-file Python app contain the project's own Python and browser code, inline artwork, synthetic Gatehouse fixture and license files. The source archive adds documentation, scripts, tests, synthetic data, lockfiles and recorded media. The demo archive includes the same app and sample handoffs. No third-party Python library, JavaScript library, font file, browser, Git binary, previous plugin implementation, private editor source, model or recording of a real conversation is distributed.

The runtime uses Python's standard library and invokes the user's Git installation as a separate program. Build and QA tools are installed independently. Their source is absent from the release packages. The developer lockfiles pin packages and checksums.

| Development tools | License indicated by package metadata or included license |
| --- | --- |
| Hatchling, pytest, pytest-cov, Ruff, attrs, iniconfig, jsonschema, jsonschema-specifications, pluggy, referencing, rpds-py, Prettier | MIT |
| coverage, trove-classifiers, Playwright, playwright-core | Apache-2.0 |
| packaging | Apache-2.0 OR BSD-2-Clause |
| Pygments, colorama | BSD-2-Clause and BSD-3-Clause respectively |
| pathspec, axe-core, @axe-core/playwright | MPL-2.0 |
| typing-extensions | PSF-2.0 |

The review covers the declared [Python lockfile](../uv.lock) and [browser lockfile](../qa/package-lock.json), including conditional dependencies. Chromium, FFmpeg, uv and security scanners are external development tools. No tool binary is bundled. Recheck this inventory before adding runtime dependencies or vendored material.

## Before distribution

This is an engineering review of the candidate's contents and licenses. It does not establish legal ownership or constitute legal advice. The rights holder should confirm contributor attribution, authority to license the code and media, and permission to use the project name and visual identity before publication. References to external products describe ordinary interoperability and convey no endorsement.
