<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg?v=bold-2">
    <img src="docs/assets/readme-header-light.svg?v=bold-2" alt="Freehand. Donnez carte blanche au modèle !" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://microsoft.github.io/FreeHand/"><img alt="Project Page" src="https://img.shields.io/badge/project_page-FreeHand-FF8A2A?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="https://arxiv.org/abs/2612.02442"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2612.02442-FF4A4A?style=for-the-badge&logo=arxiv&logoColor=white&labelColor=0B0B0C"></a>
  <a href="https://pypi.org/project/freehand-ai/"><img alt="PyPI" src="https://img.shields.io/pypi/v/freehand-ai?style=for-the-badge&logo=pypi&logoColor=white&labelColor=0B0B0C&color=0E9FD8"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10+-D43DD0?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0B0C"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <b>Français</b> · <a href="README.es.md">Español</a></p>
<p align="center"><sub>Ceci est une traduction ; en cas de divergence avec le README anglais, la version anglaise fait foi.</sub></p>

# Freehand

<!-- agentopt-series-line:start -->
> 🧭 **Freehand fait partie de la série AgentOpt**, qui couvre chaque partie d’un système d’agents : [SkillLens](https://microsoft.github.io/SkillLens/) · [SkillOpt](https://microsoft.github.io/SkillOpt/) · [Resource2Skill](https://microsoft.github.io/Resource2Skill/) · [EnvOpt](https://microsoft.github.io/EnvOpt/) · [EvalOpt](https://microsoft.github.io/EvalOpt/) · **Freehand**. Voir la [page de la série AgentOpt](https://microsoft.github.io/SkillOpt/agentopt/).
<!-- agentopt-series-line:end -->

<p align="center">
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/daily?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/weekly?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
</p>

**Un harnais d'agent (agent harness) qui laisse les décisions au modèle.**

Freehand donne à un modèle de pointe une description de son environnement d'exécution d'environ 200 mots, un seul outil
`bash` et le contrôle de son propre contexte. Face à Codex, Claude Code, Gemini CLI, OpenCode, Pi et DeepSeek Harness,
sur cinq benchmarks avec trois familles de modèles, il a obtenu le meilleur score et le coût le plus bas dans toutes les
configurations que nous avons testées, et il a été le plus rapide en moyenne.

**Utilisez-le avec un modèle de pointe.** Comme Freehand laisse les décisions au modèle, il porte ses fruits lorsque le
modèle sait bien les prendre : avec des modèles moins performants, les harnais traditionnels font encore mieux
([Résultats](#résultats)).

[Démarrage rapide](#démarrage-rapide) · [Article](https://arxiv.org/abs/2612.02442) · [Utilisation](docs/usage.md) ·
[Passerelles](docs/gateway.md) · [Benchmarks](docs/benchmarks.md) · [Sécurité](docs/security.md) · [Journal des
modifications](CHANGELOG.md)

> Version alpha. **Freehand n'a pas de bac à sable :** les commandes du modèle s'exécutent avec vos autorisations, sans
> aucune demande de confirmation préalable. Utilisez un conteneur ou une VM pour du code auquel vous ne faites pas
> confiance ([procédure](docs/container.md)), et lisez le [modèle de sécurité](docs/security.md).

<p align="center">
  <img src="docs/assets/readme-header-benchmarks.png" alt="Freehand face aux harnais officiels, à OpenCode, à Pi et à DeepSeek Harness, en moyenne sur cinq benchmarks avec GPT-6-astra et Claude Opus 5.5 : meilleur score moyen (63.2%), coût moyen par tâche le plus bas ($3.41) et temps moyen normalisé par tâche le plus court (31.7 minutes).">
</p>

## Actualités

- **[2026.12]** 🪟 **Freehand fonctionne désormais en mode natif sous Windows (préversion).** Utilisez la CLI,
  l’interface web et l’application de bureau x64 sans WSL. [Guide d’installation](docs/windows.md).
- **[2026.12]** ⭐ Merci à toutes celles et ceux qui ont mis une étoile à Freehand ! Retrouvez-les tous sur la [page des stargazers](https://microsoft.github.io/FreeHand/stargazers/).
- **[2026.12]** 📄 Publication de [l'article Freehand](https://arxiv.org/abs/2612.02442) et mise en open source de `freehand-ai` sur [PyPI](https://pypi.org/project/freehand-ai/).

## Installation

Plateformes prises en charge : **macOS, Linux et Windows (préversion)**, y compris Linux sous WSL2. Les versions
pour ordinateur ciblent macOS (Apple Silicon et Intel), Linux x64 et Windows x64 ; voir
[desktop/README.md](desktop/README.md).

**Windows natif (préversion) :** Nécessite Freehand 0.2.0 ou une version ultérieure.

- **Bureau :** [Installez l’application pour Windows x64](#windows-x64). Inutile d’installer la CLI séparément.
- **CLI et web :** Installez [Git for Windows](https://git-scm.com/download/win) et [uv](https://docs.astral.sh/uv/).
  Dans PowerShell, exécutez `uv tool install --python 3.12 freehand-ai`, puis `freehand doctor` pour vérifier
  Git Bash. Pour installer à partir des sources, exécutez `.\install.ps1` à la racine du dépôt.

Consultez le [guide Windows](docs/windows.md) pour les mises à jour et les limites de cette préversion.

Sur macOS ou Linux :

```bash
curl -LsSf https://raw.githubusercontent.com/microsoft/FreeHand/main/install.sh | sh
```

Sur macOS ou Linux, vous pouvez aussi installer Freehand depuis
[PyPI](https://pypi.org/project/freehand-ai/) (Python 3.10+) :

```bash
pip install freehand-ai
# ou : uv tool install freehand-ai
```

Le script installe [uv](https://docs.astral.sh/uv/) s'il est absent, puis Freehand avec son propre Python 3.12. Si vous
avez déjà uv, l'équivalent est `uv tool install --python 3.12 git+https://github.com/microsoft/FreeHand`.
`freehand update` met à jour l'une ou l'autre installation. Pour travailler sur Freehand lui-même, consultez
[Développement](#développement).

## Démarrage rapide

### Terminal

```bash
freehand login            # Continue with ChatGPT (Plus or Pro); or an API key: freehand login openai | anthropic
cd your/project
freehand                  # interactive session in this directory
freehand -c               # continue the last session here
freehand -p "fix the failing test"   # headless: activity on stderr, the final summary on stdout
freehand web              # the same sessions in a browser window
```

Toutes les commandes, touches, commandes slash et paramètres sont décrits dans [docs/usage.md](docs/usage.md) et
[docs/config.md](docs/config.md).

### Application de bureau (bêta)

<p align="center">
  <img src="docs/assets/desktop-demo.webp" width="900" alt="L'application de bureau Freehand s'ouvre sur son logo animé. Dans le projet textkit, la requête est « Add a word_count function to textkit.py, with tests. » GPT-6-astra lit le code, ajoute la fonction et sept tests, les exécute et indique que les 12 tests réussissent.">
  <br>
  <sub>GPT-6-astra dans l'application de bureau, dès le lancement. Les 22 secondes de travail du modèle sont lues en accéléré (2×).</sub>
</p>

L'application de bureau est facultative : les fichiers, les modifications, Git et un terminal sont affichés à côté de
la conversation, et elle partage ses sessions et ses paramètres avec le terminal.

Connectez-vous depuis l'application ou avec `freehand login`. Pour en savoir plus, consultez
[desktop/README.md](desktop/README.md), [docs/web-ui.md](docs/web-ui.md) et [docs/workbench.md](docs/workbench.md).

#### Windows x64

Installez [Git for Windows](https://git-scm.com/download/win), puis téléchargez et lancez `Freehand-Setup-*.exe` depuis
[GitHub Releases](https://github.com/microsoft/FreeHand/releases). Ouvrez **Freehand** depuis le menu Démarrer. L’application
inclut la CLI. L’installeur de préversion n’est pas signé : si SmartScreen le bloque, vérifiez le fichier avec
`SHA256SUMS-desktop.txt`, puis choisissez **Informations complémentaires** et **Exécuter quand même**. Vous pouvez aussi
[compiler l’application à partir des sources](docs/windows.md#build-the-desktop-app).

#### macOS et Linux

Des installeurs d'aperçu non signés (macOS Apple Silicon `.dmg`/`.zip` et Linux `.AppImage`, `.deb` et `.rpm`) sont
disponibles sur [GitHub Releases](https://github.com/microsoft/FreeHand/releases). Les versions macOS signées et
notariées n'étant pas encore publiées, glissez **Freehand.app** dans **Applications** puis supprimez une fois
l'attribut de quarantaine avant le premier lancement :

```bash
xattr -cr /Applications/Freehand.app
```

Vous pouvez aussi la compiler à partir des sources (Node 22.12 ou version ultérieure, et `freehand`
installé comme indiqué dans [Installation](#installation)) :

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand/desktop
npm install
npm run app        # builds desktop/dist/mac-arm64/Freehand.app; `npm start` runs it without building
```

## L'idée

https://github.com/user-attachments/assets/ed6a45ba-9923-444d-b872-0a55e5368f16

« La leçon amère » (The Bitter Lesson) soutient que les connaissances intégrées aux systèmes d'IA aident au début, puis
finissent par être dépassées par des méthodes générales. Les principaux harnais en intègrent énormément : les prompts
prescrivent la manière d'aborder une tâche, les suites d'outils et les délais d'expiration figent la façon d'agir, et le
compactage déclenché par un seuil décide de ce qu'il faut retenir, le tout avant même que le modèle ait vu la tâche.
Pour les modèles moins performants, ces préréglages sont une béquille ; pour les modèles de pointe, ils deviennent une
cage. Freehand suit une seule règle : **donner au modèle un shell, sa propre mémoire et un compteur, et le laisser
décider de tout le reste.**

<p align="center">
  <img src="docs/assets/harness-overview.png" width="900"
       alt="Les principaux harnais (Codex, Claude Code, Gemini CLI, DeepSeek Harness, OpenCode, Pi) donnent au modèle des instructions détaillées, plus de 20 outils prédéfinis, des rappels pendant l'exécution et un compactage automatique à seuil fixe. Freehand lui donne une description de son environnement d'exécution d'environ 200 mots et un seul outil bash dont le modèle fixe lui-même les délais d'expiration, et le modèle élague son propre historique.">
</p>

| Décision | Harnais typique | Freehand |
|---|---|---|
| Comment aborder la tâche (stratégie) | règles, flux de travail et rappels dans un long prompt système | un prompt purement descriptif de l'environnement d'exécution, sans règles |
| Quels outils utiliser (exécution) | des dizaines d'outils conçus à l'avance | un seul outil `bash`, à partir duquel le modèle construit ce dont la tâche a besoin |
| Durée d'exécution d'une commande (exécution) | délais d'expiration et intervalles d'interrogation fixes | le modèle fixe le délai d'expiration de chaque commande et peut lancer des tâches en mode détaché |
| Ce qui reste dans le contexte (mémoire) | compactage automatique à seuil fixe | le modèle gère son propre contexte pendant l'exécution |

Le compactage automatique reste disponible en option et est désactivé par défaut. Si vous le préférez,
activez-le dans **Settings → Context** ou dans `config.json` ;
voir [docs/config.md](docs/config.md#optional-context-compaction).
Son implémentation est adaptée de [pi](https://github.com/badlogic/pi-mono).

Avant le début de la tâche, le modèle voit environ 0.35K jetons et un seul outil. Après chaque tour, il voit aussi son
propre compteur : taille du contexte, jetons (avec la part mise en cache), coût et temps écoulé.

La partie destinée au modèle reste volontairement aussi réduite. La partie destinée aux humains est complète :
l'application de bureau (bêta), une interface dans le navigateur (`freehand web`) et une interface en terminal, avec
affichage Markdown en continu, interruption, sessions et reprise, annulation par tour, changement de modèle, affichage
du coût et du contexte, et export HTML.

## Résultats

Sur 11 configurations (cinq benchmarks avec GPT-6-astra, Claude Opus 5.5 et Gemini 4 Carbon), Freehand a obtenu le
meilleur score et le coût le plus bas dans chacune d'elles, ainsi que le temps moyen par tâche le plus court. Face aux
harnais officiels, il a obtenu 5.1 points de plus pour un coût inférieur de 45%, et il a aussi battu OpenCode, Pi,
DeepSeek Harness et mini-swe-agent, qui n'utilise que bash. Lors d'une réexécution contrôlée, côte à côte, sur les mêmes
machines et les mêmes points de terminaison d'API, chacun des autres harnais a mis 17–62% plus de temps.

| Benchmark | Modèle | Freehand (score · coût par tâche) | Harnais officiel (score · coût par tâche) |
|---|---|---|---|
| Terminal-Bench 4 | GPT-6-astra | **57.1%** · **$3.34** | Codex 54.6% · $6.13 |
| | Claude Opus 5.5 | **61.9%** · **$3.38** | Claude Code 54.9% · $4.91 |
| | Gemini 4 Carbon | **57.1%** · **$8.76** | Gemini CLI 49.5% · $13.72 |
| Terminal-Bench Science | GPT-6-astra | **63.8%** · **$8.54** | Codex 58.1% · $12.99 |
| | Claude Opus 5.5 | **55.2%** · **$8.16** | Claude Code 54.3% · $12.86 |
| Agents' Last Exam | GPT-6-astra | **67.5%** · **$2.06** | Codex 63.6% · $4.64 |
| | Claude Opus 5.5 | **66.5%** · **$1.20** | Claude Code 62.2% · $2.29 |
| OSWorld 2.1 | GPT-6-astra | **76.2%** · **$4.51** | Codex 68.3% · $15.33 |
| | Claude Opus 5.5 | **80.1%** · **$2.09** | Claude Code 74.9% · $4.47 |
| AutomationBench | GPT-6-astra | **49.5%** · **$0.61** | Codex 44.8% · $0.89 |
| | Claude Opus 5.5 | **54.4%** · **$0.19** | Claude Code 47.9% · $0.27 |

Avec des modèles de gamme inférieure, l'ordre s'inverse. Sur Terminal-Bench 4, le harnais officiel obtient un meilleur
score avec GPT-6 Sol (Codex 34.9% contre 29.2%), Claude Sonnet 5.5 (Claude Code 41.6% contre 34.9%) et
DeepSeek V4.1 Flash (DeepSeek Harness 28.9% contre 23.8%). Freehand est conçu pour les modèles de pointe ; avec un
modèle plus petit, le harnais officiel de ce modèle vous conviendra peut-être mieux.

Les autres systèmes de référence, les études d'ablation et les analyses figurent dans l'article.

### Exécuter les benchmarks

**Pour les benchmarks, utilisez le moteur d'exécution de Freehand en mode non interactif.** Il utilise la même boucle
d'agent et le même prompt système de base que la version interactive, sans demander au modèle de décrire les commandes
à l'utilisateur. Les messages de progression et les suggestions de questions de suivi sont désactivés par défaut.

- **Benchmarks basés sur Harbor :** Utilisez l'[adaptateur Harbor](docs/benchmarks.md#using-harbor) intégré.
- **Autres frameworks d'évaluation :** Lancez le [moteur de Freehand](src/freehand/runtime/) directement dans
  l'environnement de la tâche. Avec l'API Responses par défaut, Python 3.9 ou ultérieur et sa bibliothèque standard
  suffisent.
- **Automatisation simple :** Utilisez `freehand -p` pour exécuter des tâches sans interaction avec votre configuration
  locale.

Pour l'installation et la configuration, consultez [Exécuter les benchmarks](docs/benchmarks.md).

## Modèles et fournisseurs

| Fournisseur | Comment se connecter |
|---|---|
| OpenAI (par défaut) | `freehand login`, avec un abonnement ChatGPT Plus ou Pro, ou `freehand login openai` avec une clé API |
| Anthropic | `freehand login anthropic`, puis `freehand --provider anthropic` |
| Toute API Chat Completions compatible avec OpenAI | `freehand --provider openai-chat --api-base <url> --model <id> --api-key-env <VAR>` |
| Une passerelle comme LiteLLM, pour GPT, Claude et Gemini derrière une seule clé | [docs/gateway.md](docs/gateway.md) |

Dans une session en cours, `/model` change de modèle, et de fournisseur avec lui.

## Sécurité

Freehand est un outil local qui agit avec vos autorisations. Il n'a ni bac à sable ni demande d'approbation : c'est vous
qui tracez la limite autour de Freehand, et à l'intérieur, chaque décision revient au modèle.

- Les commandes s'exécutent sous votre identité, avec vos fichiers, votre réseau, vos identifiants et vos variables
  d'environnement.
- Pour du code auquel vous ne faites pas confiance, utilisez un conteneur ou une VM :
  [docs/container.md](docs/container.md).
- Le contenu du dépôt est une entrée non fiable. `AGENTS.md` et les compétences du projet ne sont chargés que dans les
  dossiers que vous avez approuvés.
- Aucune télémétrie. Freehand ne communique qu'avec le service de modèle et les serveurs MCP que vous configurez (dans
  les interfaces web et de bureau, les liens web publics présents dans les réponses chargent aussi les favicons des
  sites depuis le service de favicons de Google ; voir [docs/security.md](docs/security.md)).

Le modèle de sécurité complet, y compris l'annulation, les fichiers locaux et l'interface dans le navigateur, est décrit
dans [docs/security.md](docs/security.md). Pour signaler une vulnérabilité, consultez [SECURITY.md](SECURITY.md).

## Développement

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand
uv sync --extra dev
uv run pyflakes src tests
uv run pytest -q
```

L'organisation du code et les règles à suivre pour une modification se trouvent dans [CONTRIBUTING.md](CONTRIBUTING.md)
et [AGENTS.md](AGENTS.md).

<!-- agentopt-series:start -->
## 🧭 Série AgentOpt

Freehand fait partie de la série **AgentOpt** de Microsoft Research. Chaque projet traite une partie d’un système d’agents : ses compétences, ses environnements d’entraînement, l’évaluateur qui le juge ou le harnais dans lequel il s’exécute. Les projets sont classés par date de publication.

| Projet | Rôle | Article | Code | Page du projet |
|---|---|---|---|---|
| SkillLens | Étudie ce qui rend utiles les compétences générées par un modèle, de l’expérience à l’extraction puis à l’usage | [arXiv](https://arxiv.org/abs/2605.23899) | [Code](https://github.com/microsoft/SkillLens) | [Page du projet](https://microsoft.github.io/SkillLens/) |
| SkillOpt | Entraîne des compétences réutilisables en langage naturel pour des agents figés | [arXiv](https://arxiv.org/abs/2605.23904) | [Code](https://github.com/microsoft/SkillOpt) | [Page du projet](https://microsoft.github.io/SkillOpt/) |
| Resource2Skill | Transforme des tutoriels et autres ressources humaines en compétences exécutables pour agents | [arXiv](https://arxiv.org/abs/2606.29538) | [Code](https://github.com/microsoft/Resource2Skill) | [Page du projet](https://microsoft.github.io/Resource2Skill/) |
| EnvOpt | Construit les environnements d’entraînement dont un agent a besoin | [arXiv](https://arxiv.org/abs/2611.41901) | [Code](https://github.com/microsoft/EnvOpt) | [Page du projet](https://microsoft.github.io/EnvOpt/) |
| EvalOpt | Fait évoluer des évaluateurs pour des tâches ouvertes à partir de retours humains | [arXiv](https://arxiv.org/abs/2612.02431) | [Code](https://github.com/microsoft/EvalOpt) | [Page du projet](https://microsoft.github.io/EvalOpt/) |
| **Freehand** (ce dépôt) | Un harnais d’agent qui laisse les décisions au modèle | [arXiv](https://arxiv.org/abs/2612.02442) | [Code](https://github.com/microsoft/FreeHand) | [Page du projet](https://microsoft.github.io/FreeHand/) |

D’autres projets AgentOpt sont en préparation. Voir la [page de la série AgentOpt](https://microsoft.github.io/SkillOpt/agentopt/).
<!-- agentopt-series:end -->

## Contribuer

Ce projet accueille volontiers les contributions et les suggestions. Consultez [CONTRIBUTING.md](CONTRIBUTING.md).

## Citation

Si Freehand vous est utile dans vos recherches, merci de le citer :

```bibtex
@article{zeng2026freehand,
  title  = {Freehand: The Bitter Lesson Comes to Agent Harnesses},
  author = {Zeng, Zezi and Zhao, Yuke and Tian, Muzhao and Yang, Yifan and Dai, Qi and Liu, Bei and Qiu, Kai
            and Luo, Zhaoxin and Li, Ji and Fu, Rao and Castro, Carlos and Fu, Shengyu and Zhuang, Bohan
            and Zhu, Jihua and Luo, Chong},
  journal = {arXiv preprint arXiv:2612.02442},
  year   = {2026}
}
```

## Marques commerciales

Ce projet peut contenir des marques commerciales ou des logos de projets, de produits ou de services. L'utilisation
autorisée des marques commerciales ou des logos de Microsoft est soumise aux [directives de Microsoft relatives aux
marques commerciales et à l'image de
marque](https://www.microsoft.com/legal/intellectualproperty/trademarks/usage/general) et doit s'y conformer.
L'utilisation de marques commerciales ou de logos de Microsoft dans des versions modifiées de ce projet ne doit pas
prêter à confusion ni laisser supposer un parrainage de Microsoft. Toute utilisation de marques commerciales ou de logos
de tiers est soumise aux politiques de ces tiers.

Freehand n'est ni affilié à OpenAI, Anthropic ou Google, ni approuvé par eux. ChatGPT, Codex, Claude, Claude Code,
Gemini et Gemini CLI sont des marques commerciales de leurs propriétaires respectifs et ne sont cités ici que pour
décrire la compatibilité.

## Licence

MIT. Consultez [LICENSE](LICENSE).
