<div align="center">
  <img src="docs/assets/readme-header.png" alt="MonoShell-harness" width="680" />

  <p>
    <a href="README.md">English</a> · <b>Français</b>
  </p>

  <p>
    <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-10b981?style=flat-square" alt="License: MIT" /></a>
    <a href="docs/security.md"><img src="https://img.shields.io/badge/execution-shell%3DFalse-22d3ee?style=flat-square" alt="shell=False" /></a>
    <a href="docs/security.md"><img src="https://img.shields.io/badge/security-ShellPlan%20%2B%20ParseGapGuard-0ea5e9?style=flat-square" alt="ShellPlan + ParseGapGuard" /></a>
    <a href="docs/usage.md"><img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-64748b?style=flat-square" alt="Cross-Platform" /></a>
  </p>

  <p>
    <strong>Un harnais d'agent de codage minimaliste et sécurisé par conception.</strong><br />
    Une boucle. Un seul outil typé <code>monoshell</code>. Zéro <code>shell=True</code>.
  </p>
</div>

---

## Qu'est-ce que MonoShell-harness ?

**MonoShell-harness** (`monoshell` / `msh`) est un harnais d'IA qui intègre un agent avec lequel vous pouvez travailler comme avec FreeHand, doté d'une interface terminal inspirée d'OpenCode et d'une exécution sécurisée nativement sur Windows, macOS et Linux.

Un agent d'IA est un logiciel capable d'interagir avec son environnement et d'effectuer des actions pour atteindre un objectif défini. Son fonctionnement repose essentiellement sur un modèle de langage complexe fonctionnant en boucle et en temps réel. Les agents d'IA peuvent accéder à des outils, des services externes, voire à d'autres agents d'IA pour les aider à atteindre leurs objectifs.

## Pourquoi MonoShell-harness ?

| Capacité | Harnais classique | `microsoft/FreeHand` | `MonoShell-harness` |
| --- | --- | --- | --- |
| **Surface d'outils** | 15–30 outils redondants | 1 outil `bash` brut | **1 outil typé `monoshell`** (`ActionPlan`) |
| **Exécution** | `shell=True` / `bash -c` | Sous-processus `bash` | **`shell=False` uniquement** (`ShellPlanExecutor`) |
| **Sécurité** | Règles dans le prompt | Permissions OS | **`CapabilityPolicy` + `ParseGapGuard`** |
| **Windows natif** | Souvent POSIX / WSL | POSIX d'abord | **Natif Windows, macOS & Linux** |
| **Mémoire** | Compactage opaque | Transcript auto-éditable | **Transcript auto-éditable + compactage optionnel** |
| **Sessions & Rewind** | Linéaire ou absent | Par fichiers | **Sessions nommées + `/rewind` par tour + export HTML** |
| **SDK Fournisseurs** | SDK lourds | Spécifique fournisseur | **HTTP stdlib sans SDK** (7 fournisseurs + retries) |

> *Inspiré par la philosophie minimaliste de [microsoft/FreeHand](https://github.com/microsoft/FreeHand), réimaginée pour être nativement multiplateforme et sécurisée par conception.*

## Démarrage rapide

Nécessite **Node.js 18+** (ou **Python 3.10+** / [uv](https://docs.astral.sh/uv/)).

### Installer la compétence (`skills.sh`) ou lancer directement avec `npx`

**Installer la skill dans ton agent IA (Antigravity, Claude Code, Codex, Cursor) :**

```bash
npx skills add karimgamin2000-beep/MonoShell-harness
```

**Lancer la CLI directement avec `npx` (sans installation préalable) :**

```bash
npx github:karimgamin2000-beep/MonoShell-harness
```

Avec des options (ex. mode headless `-p`) :

```bash
npx github:karimgamin2000-beep/MonoShell-harness -p "Résume ce dépôt"
```

### Ou installer globalement (`monoshell` / `msh`)

**Via `uv` / `pip` :**

```bash
uv tool install git+https://github.com/karimgamin2000-beep/MonoShell-harness
# ou : pip install git+https://github.com/karimgamin2000-beep/MonoShell-harness
```

**Ou via script en 1 ligne :**

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/karimgamin2000-beep/MonoShell-harness/main/install.sh | sh
```

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/karimgamin2000-beep/MonoShell-harness/main/install.ps1 | iex
```

```bash
# Mode interactif (TUI style OpenCode avec logo MONOSHELL)
export OPENAI_API_KEY="sk-..."
uv run monoshell

# Mode headless (-p)
uv run monoshell -p "Ajoute des tests unitaires et lance pytest"

# Reprendre la dernière session ou exporter en HTML
uv run monoshell -c
uv run monoshell --session auth-refactor --export-html rapport.html
```

Commandes interactives : `/help`, `/new`, `/theme`, `/sessions`, `/rewind <tour>`, `/export [chemin]`, `/cost`, `/model <nom>`, `/provider <nom>`, `/config`, `/exit`.

Consultez [docs/usage.md](docs/usage.md), [docs/security.md](docs/security.md), [docs/config.md](docs/config.md) et [docs/architecture.md](docs/architecture.md) pour la documentation complète.

## Développement & Tests

```bash
uv run pytest -v
uv run ruff check src tests
```

## Licence

MIT — voir [LICENSE](LICENSE).
