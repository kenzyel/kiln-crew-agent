<div align="center">

  <img src="assets/logo-kiln-crew-agent.png" alt="Kiln Crew Agent logo" width="110" />

  <h1>Kiln Crew Agent</h1>
  <p><strong>Build with a crew, not just a chat.</strong></p>
  <p>A local-first multi-agent desktop workspace for software projects, AI collaboration, and workflow orchestration.</p>

  <p>
    <code>v0.1.12</code> &nbsp;·&nbsp;
    <code>Windows Desktop</code> &nbsp;·&nbsp;
    <code>Tauri 2</code> &nbsp;·&nbsp;
    <code>FastAPI + LangGraph</code>
  </p>
  <p><a href="#overview">Overview</a> · <a href="#features">Features</a> · <a href="#gallery">Gallery</a> · <a href="#getting-started">Getting started</a> · <a href="#architecture">Architecture</a></p>

  <img src="docs/screenshots/chat.jpg" alt="Kiln Crew Agent Prism group workspace with a demo crew of four agents" width="100%" />

</div>

## Overview

Kiln Crew Agent organizes AI-assisted software development around a team of specialized agents. Instead of switching between isolated conversations, create a group, choose a coordinator and members, attach a project, and monitor work in one desktop interface.

The current **Prism** workspace supports local, hybrid, and cloud model routing, task tracking, workspace operations, and reviewable tool actions. Its local-first architecture uses a Python backend and SQLite storage, with optional external providers.

## Features

| Area | Highlights |
| :--- | :--- |
| **Crew Chat** | Group conversations, coordinator and member roster, agent mentions, context tracking, and conversation controls. |
| **Agent Directory** | 30 built-in agent roles across planning, development, quality, design, security review, and technical documentation. |
| **Agent Builder** | Configure custom agent identities, instructions, model preferences, and allowed tools. |
| **Agent Network & Workflows** | Visualize the crew, inspect workflow tasks and dependencies, monitor activity, and review run history. |
| **Project Workspace** | Browse authorized workspace files, review changes, inspect Git status, and manage project artifacts. |
| **Model Hub** | Browse compatible GGUF models, inspect device resources, manage model downloads, and configure routing. |
| **Hybrid AI** | Integrate local Ollama models and supported cloud providers via LiteLLM, with explicitly configured credentials. |
| **Review & control** | Group-level routing, workspace policies, token budgets, approval records, and explicit review for controlled file or terminal actions. |

> [!NOTE]
> Actual AI execution depends on installed models, available resources, and configured providers. Review tool permissions and any transmission of project data. The interface and approval workflow are not a substitute for a production security review.

## Gallery

The screenshots were captured from the **v0.1.12 production frontend build**, connected to an isolated local backend. The `Demo Crew` group uses fictional sample data; no personal conversations, source files, or provider credentials are shown.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/agents.jpg" width="100%" alt="Kiln Crew Agent directory showing built-in specialized agent roles" />
      <br /><strong>Agent Directory</strong><br />
      <sub>Specialized roles · agent profiles · crew membership</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/network.jpg" width="100%" alt="Demo Crew network showing Manager coordinating Frontend Developer, QA Tester, and Code Reviewer" />
      <br /><strong>Agent Network</strong><br />
      <sub>Coordinator · team graph · workflow activity</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <img src="docs/screenshots/models.jpg" width="100%" alt="Model Hub with local model discovery, hardware profile, and provider management" />
      <br /><strong>Model Hub</strong><br />
      <sub>Local model discovery · download and import · routing</sub>
    </td>
  </tr>
</table>

## Getting started

### Requirements

- Windows desktop development environment
- Node.js and npm
- **Python 3.12** and `uv`
- Rust toolchain and Tauri 2 Windows prerequisites for native desktop builds
- Optional: Ollama and compatible local models; credentials for cloud AI providers if you choose to use them

### Clone

```powershell
git clone https://github.com/kenzyel/kiln-crew-agent.git
cd kiln-crew-agent
```

Cloning this private repository requires authorized GitHub access.

### Start the backend

In the first terminal, from the repository root:

```powershell
cd backend
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port 8765
```

### Start the frontend

In a second terminal, from the repository root:

```powershell
cd apps/desktop
npm ci
npm run dev
```

The frontend runs on `http://127.0.0.1:1420`. The backend uses a loopback-only development endpoint. For the native Tauri development shell, use `npm run tauri dev` once the required Windows/Rust tooling is installed.

> [!IMPORTANT]
> The development API token is a development default, not a production credential. Keep the server bound to localhost, never expose the development configuration directly to the internet, and configure matching API tokens if changing the defaults.

### Validate the project

```powershell
# Frontend
cd apps/desktop
npm run build
npm test
```

```powershell
# From the repository root, in another terminal
cd backend
uv run pytest
```

**Verified snapshot:** frontend production build, 25 frontend tests, and 111 backend tests passed (**136 tests total**). A native Windows installer build was not part of this verification.

## Architecture

```text
                         KILN CREW AGENT
   ┌─────────────────────────────────────────────────┐
   │ Prism desktop interface · Vite · TypeScript    │
   │ Group chat · agent directory · model hub       │
   └────────────────────────┬────────────────────────┘
                            │ Tauri / local HTTP API
   ┌────────────────────────▼────────────────────────┐
   │ FastAPI backend                                │
   │ Agent runtime · LangGraph · workflow scheduler │
   │ Tool approvals · project services              │
   └─────────────┬─────────────────────┬─────────────┘
                 │                     │
          SQLite and local        AI provider layer
          workspace state         Ollama / LiteLLM
```

| Path | Responsibility |
| :--- | :--- |
| `apps/desktop/src/studio/` | Current Prism workspace runtime, templates, and view logic |
| `apps/desktop/src/` | Frontend components, agent/workspace features, and API integration |
| `apps/desktop/src-tauri/` | Native desktop shell, backend integration, and build configuration |
| `backend/app/` | FastAPI, agent runtime, providers, orchestration, workspace services, and policies |
| `backend/migrations/` | SQLite schema migrations |
| `backend/tests/` | API, runtime, workflow, policy, and integration tests |
| `assets/` | Kiln Crew Agent branding |
| `docs/screenshots/` | Verified product screenshots |

## Privacy and local state

This repository contains only the current source snapshot and documentation. Application databases, model weights, downloaded artifacts, provider credentials, personal profiles, earlier development reports, and installer binaries are excluded. Real credentials are configured outside source control; the backend includes an OS keyring integration.

## License and attribution

The application does not currently have a public license declaration. Third-party dependencies retain their respective licenses. See the supplied [dependency license inventory](docs/dependency-licenses.csv) for review.

<div align="center">
  <sub>Built by <a href="https://github.com/kenzyel">kenzyel</a> · Kiln Crew Agent v0.1.12</sub>
</div>

