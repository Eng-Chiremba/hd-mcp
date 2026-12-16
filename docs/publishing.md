# Installing and publishing HD MCP

Use Python 3.11 or newer in a fresh virtual environment. Until a verified release
appears on PyPI, download the python-dist artifact from a successful CI run on
a reviewed commit. Extract it into an empty directory and run these commands there
for version 0.1.1. Substitute the exact filename from the artifact for later versions.

```powershell
py -3.11 -m venv .venv
.venv/Scripts/python -m pip install ./hd_mcp-0.1.1-py3-none-any.whl
.venv/Scripts/python -m pip check
.venv/Scripts/hd-mcp --simulate --list-ports
```

After the maintainer verifies project ownership and the release at
https://pypi.org/project/hd-mcp/ use
`python -m pip install hd-mcp==0.1.1` in an activated environment.
For a later release choose its exact verified version. Keep the working environment
until the new one passes discovery and the simulated discovery checks.

## Maintainer setup

1. Merge the reviewed CI workflow and source into main after checking the Linux,
   Windows and firmware jobs. Require review for changes to the workflow.
2. In repository Settings → Environments create **pypi**. Restrict deployment
   to release tags matching `v*.*.*` and require a trusted reviewer. Protect
   the tags with a repository ruleset. Do this before enabling the publisher.
3. In [PyPI publishing](https://pypi.org/manage/account/publishing/) add a pending
   GitHub publisher for a new project. For an existing project use its Publishing
   settings. The exact fields are project **hd-mcp**, owner **Eng-Chiremba**,
   repository **hd-mcp**, workflow **ci.yml**, environment **pypi**.
   Pending publishers do not reserve names. See the
   [PyPI guide](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
   No PyPI token belongs in this repository.
4. Match the version in pyproject.toml and the package, update release notes,
   tag the approved main commit with v followed by the exact version and push
   that tag. A tag push runs tests only.
5. In GitHub Actions → CI → Run workflow select the matching tag and explicitly
   enable publish. Review the commit and test results before deployment approval.
   The workflow checks main ancestry and version, then sends the same wheel and
   source archive that passed CI to PyPI. Only the publish job requests OIDC.
6. Verify both hashes on PyPI against the run artifact, install the pinned version
   in a fresh environment and repeat the checks above. Existing tags that predate the workflow cannot publish. If a release is defective,
   yank it on PyPI, revert to the last verified version and release a new patch.
   Never reuse a published version.

