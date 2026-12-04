# GitHub Pages website

- Website: https://twerdster.github.io/DirtyShare/
- Source repository: https://github.com/twerdster/DirtyShare
- Landing-page source: [site/](../site)
- Deployment workflow: [.github/workflows/pages.yml](../.github/workflows/pages.yml)

The user authorized publishing this dedicated GitHub repository and Pages site. PyPI publication is a separate step. The existing personal GitHub Pages site is not part of this project's source or deployment.

## Build and preview

```sh
python3 tools/build_site.py
python3 tests/test_site.py --site build/site
python3 -m http.server 8912 --bind 127.0.0.1 --directory build
```

Open `http://127.0.0.1:8912/site/`. The nested preview path exercises project-site asset URLs. Stop the task-owned preview when finished.

The build copies the static HTML/CSS/JS, logo, console screenshot and local badges into `build/site/` and adds `.nojekyll`. It does not execute Python in visitors' browsers. The four-operation walkthrough is a labeled browser simulation with highlighted Python calls and a resettable exchange log. The frame encoder also runs locally in JavaScript. For real TCP, run the [four-operation Python pair](four-operations.md) or the separate `dirtyshare web` process on your machine.

The site uses relative asset URLs so it works under `/DirtyShare/`. Links to source documentation use explicit GitHub URLs. Installation uses the public GitHub source because the project is not on PyPI yet.

## Publish updates

The Pages workflow builds and validates the artifact, uploads it, and deploys through the `github-pages` environment. It runs on relevant pushes to main and supports manual dispatch. The repository's Pages source is GitHub Actions (`build_type: workflow`). Deployment permissions are limited to repository reads, Pages writes and the OIDC token used by GitHub Pages.

Before committing, reread and synchronize [SUMMARY.md](../SUMMARY.md) and [SKILL.md](../SKILL.md). Validate the generated site after source changes. Keep local paths, execution identifiers, credentials, build outputs, environments and native binaries out of public commits.

Verify the workflow's deployment result and the public URL before reporting an update as live. Do not infer deployment success from a push or a configured workflow alone.

Initial deployment was verified on 4 December 2026: [Pages run 47356718907](https://github.com/twerdster/DirtyShare/actions/runs/47356718907) succeeded for aa9410d, the public URL returned HTTP 200, and browser rendering/interaction checks passed. The public GitHub source-install command also worked in a fresh environment.

The quieter layout and four-operation demo were published on 4 December 2026 by [Pages run 47389719453](https://github.com/twerdster/DirtyShare/actions/runs/47389719453), deploying 656eb5c. Five artifact checks, the real Python pair, the exact sender code shown on the page, and desktop/mobile browser interactions passed. The public walkthrough was verified through close; it remains a simulation, with the real TCP example linked alongside it.

The shared-buffer examples were published by [Pages run 47399390248](https://github.com/twerdster/DirtyShare/actions/runs/47399390248), deploying 70e7f2d. Both exact snippets ran in separate processes, five artifact checks passed, desktop/390px layouts had no horizontal overflow, and the public section was visually verified. The task preview was stopped and viewport override reset.
