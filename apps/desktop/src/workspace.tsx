import { applyPreferences } from "./app/Personalization";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/tokens.css";
import { AppShell } from "./app/AppShell";
import { AgentsView } from "./features/agents/AgentsView";
import { ChatView } from "./features/chat/ChatView";
import { RuntimeInspector } from "./features/inspector/RuntimeInspector";
import { ModelsView } from "./features/models/ModelsView";
import { TasksView } from "./features/tasks/TasksView";
import { WorkspaceView } from "./features/workspace/WorkspaceView";

applyPreferences();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppShell
      chatSlot={<ChatView />}
      workspaceSlot={<WorkspaceView />}
      agentsSlot={<AgentsView />}
      tasksSlot={<TasksView />}
      modelsSlot={<ModelsView />}
      inspectorSlot={<RuntimeInspector />}
    />
  </StrictMode>,
);
