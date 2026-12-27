<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg?v=bold-2">
    <img src="docs/assets/readme-header-light.svg?v=bold-2" alt="Freehand. ¡Dale carta blanca al modelo!" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://microsoft.github.io/FreeHand/"><img alt="Project Page" src="https://img.shields.io/badge/project_page-FreeHand-FF8A2A?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="https://arxiv.org/abs/2612.02442"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2612.02442-FF4A4A?style=for-the-badge&logo=arxiv&logoColor=white&labelColor=0B0B0C"></a>
  <a href="https://pypi.org/project/freehand-ai/"><img alt="PyPI" src="https://img.shields.io/pypi/v/freehand-ai?style=for-the-badge&logo=pypi&logoColor=white&labelColor=0B0B0C&color=0E9FD8"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10+-D43DD0?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0B0C"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.fr.md">Français</a> · <b>Español</b></p>
<p align="center"><sub>Esta es una traducción; si difiere del README en inglés, prevalece la versión en inglés.</sub></p>

# Freehand

<!-- agentopt-series-line:start -->
> 🧭 **Freehand forma parte de la serie AgentOpt**, que cubre cada parte de un sistema de agentes: [SkillLens](https://microsoft.github.io/SkillLens/) · [SkillOpt](https://microsoft.github.io/SkillOpt/) · [Resource2Skill](https://microsoft.github.io/Resource2Skill/) · [EnvOpt](https://microsoft.github.io/EnvOpt/) · [EvalOpt](https://microsoft.github.io/EvalOpt/) · **Freehand**. Consulta la [página de la serie AgentOpt](https://microsoft.github.io/SkillOpt/agentopt/).
<!-- agentopt-series-line:end -->

<p align="center">
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/daily?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/weekly?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
</p>

**Un arnés de agente (agent harness) que deja las decisiones en manos del modelo.**

Freehand le da a un modelo de vanguardia una descripción de unas 200 palabras de su entorno de ejecución, una sola
herramienta `bash` y el control de su propio contexto. Frente a Codex, Claude Code, Gemini CLI, OpenCode, Pi y
DeepSeek Harness, en cinco benchmarks con tres familias de modelos, obtuvo la puntuación más alta y el menor costo en
todas las configuraciones que probamos, y fue el más rápido en promedio.

**Úsalo con un modelo de vanguardia.** Freehand deja las decisiones en manos del modelo, así que da sus frutos cuando el
modelo sabe tomarlas bien: con modelos menos potentes, los arneses tradicionales siguen funcionando mejor
([Resultados](#resultados)).

[Inicio rápido](#inicio-rápido) · [Artículo](https://arxiv.org/abs/2612.02442) · [Uso](docs/usage.md) ·
[Puertas de enlace](docs/gateway.md) · [Benchmarks](docs/benchmarks.md) · [Seguridad](docs/security.md) ·
[Registro de cambios](CHANGELOG.md)

> Versión alfa. **Freehand no tiene espacio aislado (sandbox):** los comandos del modelo se ejecutan con tus permisos,
> sin que nada te pida confirmación antes. Usa un contenedor o una máquina virtual para el código en el que no confíes
> ([cómo hacerlo](docs/container.md)) y lee el [modelo de seguridad](docs/security.md).

<p align="center">
  <img src="docs/assets/readme-header-benchmarks.png" alt="Freehand frente a los arneses oficiales, OpenCode, Pi y DeepSeek Harness, como promedio de cinco benchmarks con GPT-6-astra y Claude Opus 5.5: mejor puntuación media (63.2%), menor costo medio por tarea ($3.41) y menor tiempo medio normalizado por tarea (31.7 minutos).">
</p>

## Novedades

- **[2026.12]** 🪟 **Ya se puede probar Freehand de forma nativa en Windows.** Usa la CLI, la interfaz web y la
  aplicación de escritorio x64 sin WSL. [Guía de instalación](docs/windows.md).
- **[2026.12]** ⭐ ¡Gracias a todas las personas que han dado una estrella a Freehand! Puedes verlas todas en la [página de stargazers](https://microsoft.github.io/FreeHand/stargazers/).
- **[2026.12]** 📄 Publicamos el [artículo de Freehand](https://arxiv.org/abs/2612.02442) y lanzamos `freehand-ai` como código abierto en [PyPI](https://pypi.org/project/freehand-ai/).

## Instalación

Plataformas compatibles: **macOS, Linux y Windows (versión preliminar)**, incluido Linux en WSL2. La aplicación
se puede compilar para macOS (Apple Silicon e Intel), Linux x64 y Windows x64; consulta
[desktop/README.md](desktop/README.md).

**Windows nativo (versión preliminar):** Requiere Freehand 0.2.0 o posterior.

- **Escritorio:** [Instala la aplicación para Windows x64](#windows-x64). No necesitas instalar la CLI por separado.
- **CLI y web:** Instala [Git for Windows](https://git-scm.com/download/win) y [uv](https://docs.astral.sh/uv/).
  En PowerShell, ejecuta `uv tool install --python 3.12 freehand-ai` y comprueba Git Bash con `freehand doctor`.
  Para instalar desde el código fuente, ejecuta `.\install.ps1` en la raíz del repositorio.

Consulta la [guía de Windows](docs/windows.md) para conocer las opciones de actualización y las limitaciones.

En macOS o Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/microsoft/FreeHand/main/install.sh | sh
```

En macOS o Linux también puedes instalarlo desde [PyPI](https://pypi.org/project/freehand-ai/) (Python 3.10+):

```bash
pip install freehand-ai
# o: uv tool install freehand-ai
```

El script instala [uv](https://docs.astral.sh/uv/) si no lo tienes y, después, Freehand con su propio Python 3.12. Si ya
tienes uv, el equivalente es `uv tool install --python 3.12 git+https://github.com/microsoft/FreeHand`.
`freehand update` actualiza cualquiera de las dos instalaciones. Para trabajar en el propio Freehand, consulta
[Desarrollo](#desarrollo).

## Inicio rápido

### Terminal

```bash
freehand login            # Continue with ChatGPT (Plus or Pro); or an API key: freehand login openai | anthropic
cd your/project
freehand                  # interactive session in this directory
freehand -c               # continue the last session here
freehand -p "fix the failing test"   # headless: activity on stderr, the final summary on stdout
freehand web              # the same sessions in a browser window
```

Todos los comandos, teclas, comandos de barra diagonal y opciones de configuración se describen en
[docs/usage.md](docs/usage.md) y [docs/config.md](docs/config.md).

### Aplicación de escritorio (beta)

<p align="center">
  <img src="docs/assets/desktop-demo.webp" width="900" alt="La aplicación de escritorio de Freehand se abre con su logotipo animado. En el proyecto textkit, se envía la solicitud 'Add a word_count function to textkit.py, with tests.' GPT-6-astra lee el código, agrega la función y siete pruebas, las ejecuta e indica que las 12 pruebas pasan.">
  <br>
  <sub>GPT-6-astra en la aplicación de escritorio, desde el arranque. Los 22 segundos de trabajo del modelo se reproducen a velocidad 2×.</sub>
</p>

La aplicación de escritorio es opcional: los archivos, los cambios, Git y una terminal aparecen junto a la
conversación, y comparte sus sesiones y su configuración con la interfaz de terminal.

Inicia sesión desde la aplicación o con `freehand login`. Encontrarás más información en
[desktop/README.md](desktop/README.md), [docs/web-ui.md](docs/web-ui.md) y [docs/workbench.md](docs/workbench.md).

#### Windows x64

Instala [Git for Windows](https://git-scm.com/download/win) y después descarga y ejecuta `Freehand-Setup-*.exe` desde
[GitHub Releases](https://github.com/microsoft/FreeHand/releases). Abre **Freehand** desde el menú Inicio. La aplicación incluye
la CLI. El instalador preliminar no está firmado: si SmartScreen lo bloquea, comprueba el archivo con
`SHA256SUMS-desktop.txt` y elige **Más información** y **Ejecutar de todas formas**. También puedes
[compilarla desde el código fuente](docs/windows.md#build-the-desktop-app).

#### macOS y Linux

Los instaladores de vista previa sin firmar (macOS Apple Silicon `.dmg`/`.zip` y Linux `.AppImage`, `.deb` y `.rpm`)
están disponibles en [GitHub Releases](https://github.com/microsoft/FreeHand/releases). Como todavía no hay
compilaciones firmadas y notarizadas para macOS, arrastra **Freehand.app** a **Applications** y elimina el atributo
de cuarentena una vez antes de abrirla:

```bash
xattr -cr /Applications/Freehand.app
```

También puedes compilarla desde el código fuente (Node 22.12 o posterior, y `freehand` instalado como se
indica en [Instalación](#instalación)):

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand/desktop
npm install
npm run app        # builds desktop/dist/mac-arm64/Freehand.app; `npm start` runs it without building
```

## La idea

https://github.com/user-attachments/assets/ed6a45ba-9923-444d-b872-0a55e5368f16

La lección amarga (The Bitter Lesson) sostiene que el conocimiento incorporado en los sistemas de IA ayuda al principio
y que, con el tiempo, termina siendo superado por métodos generales. Los arneses más extendidos incorporan muchísimo:
los prompts prescriben cómo abordar una tarea, los conjuntos de herramientas y los tiempos de espera fijan cómo actuar,
y la compactación por umbral decide qué recordar, todo ello antes de que el modelo haya visto la tarea. Para los modelos
menos potentes, estos ajustes predefinidos son una muleta; para los modelos de vanguardia, se convierten en una jaula.
Freehand sigue una sola regla: **darle al modelo un shell, su propia memoria y un medidor, y dejar que decida todo lo
demás.**

<p align="center">
  <img src="docs/assets/harness-overview.png" width="900"
       alt="Los arneses más extendidos (Codex, Claude Code, Gemini CLI, DeepSeek Harness, OpenCode, Pi) le dan al modelo instrucciones detalladas, más de 20 herramientas predefinidas, recordatorios durante la ejecución y compactación automática con un umbral fijo. Freehand le da una descripción de unas 200 palabras de su entorno de ejecución y una sola herramienta bash cuyos tiempos de espera fija el propio modelo, y el modelo recorta su propio historial.">
</p>

| Decisión | Arnés típico | Freehand |
|---|---|---|
| Cómo abordar la tarea (estrategia) | reglas, flujos de trabajo y recordatorios en un extenso prompt del sistema | un prompt puramente descriptivo del entorno de ejecución, sin reglas |
| Qué herramientas usar (ejecución) | decenas de herramientas prediseñadas | una sola herramienta `bash`, con la que el modelo construye lo que necesite la tarea |
| Cuánto dura un comando (ejecución) | tiempos de espera e intervalos de sondeo fijos | el modelo fija el tiempo de espera de cada comando y puede ejecutar trabajos en segundo plano |
| Qué permanece en el contexto (memoria) | compactación automática con un umbral fijo | el modelo gestiona su propio contexto durante la ejecución |

La compactación automática sigue disponible como opción y está desactivada por defecto. Si la prefieres,
actívala en **Settings → Context** o en `config.json`;
consulta [docs/config.md](docs/config.md#optional-context-compaction).
Su implementación está adaptada de [pi](https://github.com/badlogic/pi-mono).

Antes de que empiece la tarea, el modelo ve unos 0.35K tokens y una sola herramienta. Después de cada turno, también ve
su propio medidor: tamaño del contexto, tokens (con la parte almacenada en caché), costo y tiempo transcurrido.

La parte que ve el modelo se mantiene así de pequeña a propósito. La parte destinada a las personas es completa: la
aplicación de escritorio (beta), una interfaz en el navegador (`freehand web`) y una interfaz de terminal, con Markdown
en streaming, interrupción, sesiones y reanudación, deshacer por turno, cambio de modelo, visualización del costo y del
contexto, y exportación a HTML.

## Resultados

En 11 configuraciones (cinco benchmarks con GPT-6-astra, Claude Opus 5.5 y Gemini 4 Carbon), Freehand obtuvo la
puntuación más alta y el menor costo en cada una de ellas, además del menor tiempo medio por tarea. Frente a los arneses
oficiales, obtuvo 5.1 puntos más con un costo un 45% menor, y también superó a OpenCode, Pi, DeepSeek Harness y
mini-swe-agent, que solo usa bash. En una nueva ejecución controlada en paralelo, en las mismas máquinas y con los
mismos puntos de conexión de API, cada uno de los demás arneses tardó un 17–62% más.

| Benchmark | Modelo | Freehand (puntuación · costo por tarea) | Arnés oficial (puntuación · costo por tarea) |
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

Con modelos de gama inferior, el orden se invierte. En Terminal-Bench 4, el arnés oficial obtiene una puntuación más
alta con GPT-6 Sol (Codex 34.9% frente a 29.2%), Claude Sonnet 5.5 (Claude Code 41.6% frente a 34.9%) y
DeepSeek V4.1 Flash (DeepSeek Harness 28.9% frente a 23.8%). Freehand está pensado para modelos de vanguardia; con un
modelo más pequeño, es posible que el arnés oficial de ese modelo te sirva mejor.

Los demás sistemas de referencia, los estudios de ablación y el análisis están en el artículo.

### Cómo ejecutar los benchmarks

**Para evaluar Freehand, usa su entorno de ejecución sin interfaz (headless).** Usa el mismo bucle del agente y el mismo
prompt base del sistema que la versión interactiva, pero no pide al modelo que describa los comandos al usuario.
Los avisos de progreso y las sugerencias de seguimiento están desactivados de forma predeterminada.

- **Benchmarks basados en Harbor:** Usa el [adaptador de Harbor](docs/benchmarks.md#using-harbor) integrado.
- **Otros marcos de evaluación:** Ejecuta el [runtime de Freehand](src/freehand/runtime/) directamente en el entorno de
  la tarea. Para la API Responses predeterminada solo necesitas Python 3.9 o posterior y su biblioteca estándar.
- **Automatización sencilla:** Usa `freehand -p` para ejecutar tareas sin interacción con tu configuración local.

Consulta [Ejecución de benchmarks](docs/benchmarks.md) para obtener instrucciones de instalación y configuración.

## Modelos y proveedores

| Proveedor | Cómo iniciar sesión |
|---|---|
| OpenAI (predeterminado) | `freehand login`, con un plan ChatGPT Plus o Pro, o `freehand login openai` con una clave de API |
| Anthropic | `freehand login anthropic` y después `freehand --provider anthropic` |
| Cualquier API de Chat Completions compatible con OpenAI | `freehand --provider openai-chat --api-base <url> --model <id> --api-key-env <VAR>` |
| Una puerta de enlace como LiteLLM, para usar GPT, Claude y Gemini con una sola clave | [docs/gateway.md](docs/gateway.md) |

En una sesión en curso, `/model` cambia el modelo y, con él, el proveedor.

## Seguridad

Freehand es una herramienta local que actúa con tus permisos. No tiene espacio aislado ni solicitudes de aprobación: tú
trazas el límite alrededor de Freehand y, dentro de él, todas las decisiones son del modelo.

- Los comandos se ejecutan con tu identidad y tienen acceso a tus archivos, tu red, tus credenciales y tus variables de
  entorno.
- Para el código en el que no confíes, usa un contenedor o una máquina virtual: [docs/container.md](docs/container.md).
- El contenido del repositorio es una entrada no confiable. `AGENTS.md` y las habilidades del proyecto solo se cargan en
  las carpetas que hayas marcado como de confianza.
- Sin telemetría. Freehand solo se comunica con el servicio del modelo y con los servidores MCP que configures (en las
  interfaces web y de escritorio, los enlaces web públicos de las respuestas también cargan los favicons de los sitios
  desde el servicio de favicons de Google; consulta [docs/security.md](docs/security.md)).

El modelo de seguridad completo, que abarca la función de deshacer, los archivos locales y la interfaz del navegador, se
describe en [docs/security.md](docs/security.md). Para notificar una vulnerabilidad, consulta
[SECURITY.md](SECURITY.md).

## Desarrollo

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand
uv sync --extra dev
uv run pyflakes src tests
uv run pytest -q
```

La organización del código y las reglas para hacer un cambio están en [CONTRIBUTING.md](CONTRIBUTING.md) y
[AGENTS.md](AGENTS.md).

<!-- agentopt-series:start -->
## 🧭 Serie AgentOpt

Freehand forma parte de la serie **AgentOpt** de Microsoft Research. Cada proyecto aborda una parte de un sistema de agentes: sus habilidades, sus entornos de entrenamiento, el evaluador que lo juzga o el arnés en el que se ejecuta. Los proyectos están ordenados por fecha de publicación.

| Proyecto | Qué hace | Artículo | Código | Página del proyecto |
|---|---|---|---|---|
| SkillLens | Estudia qué hace útiles las habilidades generadas por modelos, desde la experiencia hasta la extracción y el uso | [arXiv](https://arxiv.org/abs/2605.23899) | [Código](https://github.com/microsoft/SkillLens) | [Página del proyecto](https://microsoft.github.io/SkillLens/) |
| SkillOpt | Entrena habilidades reutilizables en lenguaje natural para agentes congelados | [arXiv](https://arxiv.org/abs/2605.23904) | [Código](https://github.com/microsoft/SkillOpt) | [Página del proyecto](https://microsoft.github.io/SkillOpt/) |
| Resource2Skill | Convierte tutoriales y otros recursos creados por personas en habilidades ejecutables para agentes | [arXiv](https://arxiv.org/abs/2606.29538) | [Código](https://github.com/microsoft/Resource2Skill) | [Página del proyecto](https://microsoft.github.io/Resource2Skill/) |
| EnvOpt | Construye los entornos de entrenamiento que necesita un agente | [arXiv](https://arxiv.org/abs/2611.41901) | [Código](https://github.com/microsoft/EnvOpt) | [Página del proyecto](https://microsoft.github.io/EnvOpt/) |
| EvalOpt | Hace evolucionar evaluadores para tareas abiertas a partir de preferencias humanas | [arXiv](https://arxiv.org/abs/2612.02431) | [Código](https://github.com/microsoft/EvalOpt) | [Página del proyecto](https://microsoft.github.io/EvalOpt/) |
| **Freehand** (este repositorio) | Un arnés de agente que deja las decisiones al modelo | [arXiv](https://arxiv.org/abs/2612.02442) | [Código](https://github.com/microsoft/FreeHand) | [Página del proyecto](https://microsoft.github.io/FreeHand/) |

Pronto llegarán más proyectos AgentOpt. Consulta la [página de la serie AgentOpt](https://microsoft.github.io/SkillOpt/agentopt/).
<!-- agentopt-series:end -->

## Contribuir

Este proyecto agradece las contribuciones y sugerencias. Consulta [CONTRIBUTING.md](CONTRIBUTING.md).

## Cómo citar

Si Freehand te resulta útil en tu investigación, te pedimos que lo cites:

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

## Marcas comerciales

Este proyecto puede contener marcas comerciales o logotipos de proyectos, productos o servicios. El uso autorizado de
las marcas comerciales o los logotipos de Microsoft está sujeto a las [directrices de marcas comerciales y de marca de
Microsoft](https://www.microsoft.com/legal/intellectualproperty/trademarks/usage/general) y debe cumplirlas. El uso de
marcas comerciales o logotipos de Microsoft en versiones modificadas de este proyecto no debe causar confusión ni dar a
entender que Microsoft lo patrocina. Cualquier uso de marcas comerciales o logotipos de terceros está sujeto a las
políticas de dichos terceros.

Freehand no está afiliado a OpenAI, Anthropic ni Google, ni cuenta con su respaldo. ChatGPT, Codex, Claude, Claude Code,
Gemini y Gemini CLI son marcas comerciales de sus respectivos propietarios y se mencionan aquí solo para describir la
compatibilidad.

## Licencia

MIT. Consulta [LICENSE](LICENSE).
