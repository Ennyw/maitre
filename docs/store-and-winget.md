# Getting Maitre into the Microsoft Store and winget (free)

Both routes are free. Once Maitre is in the Store, it installs on most PCs with no warning, because
Microsoft signs Store packages, and many work PCs allow the Store even when they block downloads. winget lets
people type `winget install Ennyw.Maitre`. That doesn't sign anything, but a winget install doesn't carry the
"downloaded from the internet" mark that sets off SmartScreen's warning.

Every release already builds both:

- `Maitre.msix`: the Store package. CI signs a copy with a throwaway certificate, installs it on a clean
  Windows machine, runs `maitre-app --self-test` and removes it again. The file itself stays unsigned,
  because the Store signs what you upload.
- `winget/<version>/*.yaml`: the three winget manifests, with the installer's SHA-256 filled in.

Both are in the *Maitre-Store-and-winget* artifact of the release workflow run.

## What only you can do

### 1. Microsoft Store (once, about 20 minutes, free)

1. Sign up as an **individual developer** at <https://storedeveloper.microsoft.com>. This is free, with no card.
   You verify with photo ID and a selfie. One account works for every app, KC included.
2. In Partner Center, choose **Apps and games > New product > MSIX or PWA app** and reserve a name. If
   "Maitre" is taken, try something like "Maitre Reviews". The display name in the package is still Maitre.
3. Open **Product management > Product identity** and copy three values into the Maitre repository, under
   **Settings > Secrets and variables > Actions > Variables**:

   | Variable | Partner Center field | Looks like |
   |---|---|---|
   | `MSIX_IDENTITY_NAME` | Package/Identity/Name | `12345Ennyw.Maitre` |
   | `MSIX_PUBLISHER` | Package/Identity/Publisher | `CN=1A2B3C4D-...` |
   | `MSIX_PUBLISHER_DISPLAY_NAME` | Package/Properties/PublisherDisplayName | your publisher name |

   These aren't secrets. The next release builds `Maitre.msix` with them.
4. For each release, download `Maitre.msix` from the workflow run's artifact. In Partner Center, start a
   submission and upload it under **Packages**. Fill in the listing (description, at least one screenshot,
   the privacy policy URL, age rating), then submit. Certification usually takes a few days.
   - The app declares **runFullTrust** (it's an ordinary desktop app). When asked why, say: *"Maitre is a
     desktop app with a tray icon and a local web server for its own window. It needs full trust to run its
     Python runtime and to start at login."*
   - Privacy policy: Maitre keeps data on the user's PC. Adapt `docs/privacy-policy-template.md` and publish it,
     for example as a GitHub Pages page.

### 2. winget (once, about 5 minutes, free)

1. Create a **classic** GitHub personal access token with only the `public_repo` scope:
   <https://github.com/settings/tokens/new>.
2. Add it to the Maitre repository as the secret `WINGET_TOKEN`, under **Settings > Secrets and variables > Actions > Secrets**.
   The same token can serve KC.

After that, every `v*` release opens a pull request to `microsoft/winget-pkgs` by itself. Microsoft's bots test
it, and once it merges, `winget install Ennyw.Maitre` works. The first submission of a new package gets a
manual review as well.

## What changes inside the app

- The Store copy never runs Maitre's own updater, because the Store updates it. Settings says so.
- It starts at login through the package's startup task. People can switch that off in
  **Settings > Apps > Startup**, so the tray's "Start with Windows" item is hidden there.
- Data still lives in `%USERPROFILE%\.maitre`, so moving between the installer, the portable zip and the Store
  copy keeps everything.
