# Code-signing Maitre for Windows

Maitre's Windows downloads are not signed today. On a home PC this means a "Windows protected your PC"
screen with a *Run anyway* button. On a managed work PC it often means a flat block: many organisations
only allow signed programs, or programs from publishers they have approved.

Signing tells Windows who published the file and proves nobody changed it. It does **not** make the
SmartScreen warning disappear on day one. Since 2024 no certificate gets instant trust, not even EV.
Reputation builds as people download signed releases without trouble, and a signed publisher keeps its
reputation from one version to the next. Unsigned files start again from nothing with every release.
On work PCs, a signature is what lets IT approve "everything from this publisher" once, instead of
approving each file.

## Options (December 2026)

| Option | Cost | Who can get it | Notes |
|---|---|---|---|
| **Azure Artifact Signing** (formerly Trusted Signing) | about $9.99 a month | Organisations in the USA, Canada, EU and UK. Individuals in the USA and Canada only | The cheapest real option for a UK *company*. Identity checks take a few business days. Signs from GitHub Actions with no hardware token |
| **OV certificate** (Sectigo, DigiCert, SSL.com and others) | about $150 to $300 a year | Anyone, worldwide, individuals included | The key must sit on a hardware token or a cloud HSM. Cloud signing services make CI signing possible for an extra fee |
| **EV certificate** | $400+ a year | Registered organisations | No longer skips SmartScreen, so it isn't worth the extra cost for this |
| **Microsoft Store** (MSIX package) | Free | Anyone with a free Store developer account | Microsoft signs the package. Store apps get no SmartScreen warning, and many work PCs allow the Store when they block downloads. It needs an MSIX build of Maitre and Store certification, a bigger job |
| **SignPath Foundation** | Free | OSI-licensed open source projects only, with no proprietary parts | Only an option if Maitre stays under an OSI licence such as AGPL with no commercial dual licence |

Sources: Microsoft's [code signing options](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options)
and [SmartScreen reputation](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation) pages,
the [Artifact Signing pricing page](https://azure.microsoft.com/en-gb/pricing/details/artifact-signing/), and the
[SignPath Foundation terms](https://signpath.org/terms).

## The free route we're taking

Paying for a certificate isn't planned. The free options are:

1. **Microsoft Store.** Free for individuals, and Microsoft signs the package. Every release builds a
   Store-ready MSIX. See [store-and-winget.md](store-and-winget.md) for the steps.
2. **winget.** Free, with no signing. Installs through winget don't carry the downloaded-file mark that sets
   off SmartScreen. Releases submit themselves once a token is added (same document).
3. **SignPath Foundation.** This doesn't fit Maitre today. Its terms exclude projects that pair an open source
   licence with a commercial licence, and Maitre is AGPL plus a commercial licence for agencies. If the
   commercial licence were dropped, Maitre would qualify, and signing could be added to `release.yml` in
   one step.

None of these help with an IT team that blocks every unsigned program. A Store install is the most likely to
be allowed there.

## Recommendation if you ever pay

- **If a UK company publishes Maitre:** Azure Artifact Signing. It costs least, needs no hardware, and
  plugs into the existing release workflow.
- **If a person publishes it:** an OV certificate with a cloud signing service, because Artifact Signing
  is not open to UK individuals.
- **Later, for the widest reach:** a Microsoft Store listing as well.

## What changes in the release workflow

`release.yml` already builds `dist\Maitre\Maitre.exe`, `Maitre-Setup.exe` and the portable zip on Windows. Signing
adds one step after PyInstaller (sign `Maitre.exe`) and one after Inno Setup (sign `Maitre-Setup.exe`), both
before the checksums. For Artifact Signing that is Microsoft's [`Azure/artifact-signing-action`](https://github.com/Azure/artifact-signing-action), with three
repository secrets for the Azure app registration. Only the tag-triggered run should sign, so pull requests
never see the credentials.
