import {SettingsPanel} from "./SettingsPanel";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Ribbon } from "./Ribbon";
import { createPortal } from "react-dom";
import { useAppStore, type NavView } from "../../stores/appStore";
import layout from "./layout.json";
import css from "./studio.css?raw";
import logo from "./kiln.png";

export function useRouteNumber() {
  const [page, setPage] = useState(readHash);
  useLayoutEffect(() => {
    const change = () => setPage(readHash());
    window.addEventListener("hashchange", change);
    window.addEventListener("kiln-route", change);
    return () => {
      window.removeEventListener("hashchange", change);
      window.removeEventListener("kiln-route", change);
    };
  }, []);
  return page;
}
export const pages = layout.rows;
const routes: Partial<Record<NavView, number[]>> = {
  chat: [0, 12, 13, 14, 26, 28, 30, 32, 55, 60, 63, 64],
  agents: [1, 15, 16, 31, 53, 58],
  projects: [2, 17, 27],
  workspace: [3, 18, 19, 20, 29, 59],
  tasks: [4, 21, 38],
  models: [39, 5, 22, 23, 33, 40, 41, 42, 43, 44, 45, 46, 56, 62],
  integrations: [8, 11, 37],
  monitor: [6, 7, 24, 34, 47, 48, 50, 51, 61],
  personalization: [49, 10, 25, 35, 52, 54, 57],
  settings: [9, 36],
};
function viewFor(id: number) {
  return Object.keys(routes).find((k) =>
    routes[k as NavView]?.includes(id),
  ) as NavView;
}
function readHash() {
  const match = /^#p(\d+)$/.exec(location.hash);
  return match && pages[Number(match[1])] ? Number(match[1]) : 0;
}
export function go(id: number) {
  if (!pages[id]) return;
  location.hash = "p" + id;
  useAppStore.getState().setActiveView(viewFor(id));
  window.dispatchEvent(new Event("kiln-route"));
}
export function usePage() {
  const view = useAppStore((s) => s.activeView);
  const [page, setPage] = useState(readHash);
  useLayoutEffect(() => {
    const sync = () => {
      const id = readHash();
      setPage(id);
      useAppStore.getState().setActiveView(viewFor(id));
    };
    sync();
    window.addEventListener("hashchange", sync);
    window.addEventListener("kiln-route", sync);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("kiln-route", sync);
    };
  }, []);
  useEffect(() => {
    if (
      view === useAppStore.getState().activeView &&
      viewFor(readHash()) !== view
    )
      go(routes[view]![0]);
  }, [view]);
  return page;
}

const markup = (index: number) => ({
  __html: layout.parts[index].replaceAll("__KILN__", logo),
});
export function Studio({
  page,
  menu,
  inspect,
  children,
  project,
}: {
  page: number;
  menu: () => void;
  inspect: () => void;
  children: ReactNode;
  project?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [root, setRoot] = useState<ShadowRoot>();
  const [compact, setCompact] = useState(
    () => localStorage.getItem("kiln.compact") === "true",
  );
  const [drawer, setDrawer] = useState(false);
  const row = pages[page];
  const standalone = viewFor(page) === "workspace";
  const mode = useAppStore((s) => s.settings?.ai_mode ?? "local");
  useLayoutEffect(() => {
    if (!standalone || !root) return;
    const target = root.querySelector(".content");
    const editor = ref.current?.nextElementSibling as HTMLElement | null;
    if (!target || !editor) return;
    const measure = () => {
      const box = target.getBoundingClientRect();
      Object.assign(editor.style, {
        position: "fixed",
        left: box.x + "px",
        top: box.y + "px",
        width: box.width + "px",
        height: box.height + "px",
      });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(target);
    window.addEventListener("resize", measure);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [root, standalone, page]);
  const doc = (layout.documents as Record<number, string>)[page];
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        root?.querySelector<HTMLButtonElement>(".fold")?.click();
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [root]);
  useLayoutEffect(() => {
    const sync = () => {
      if(ref.current){
        ref.current.dataset.theme=String(["Prism","Lagoon","Sunset"].indexOf(document.documentElement.dataset.theme??"Prism"));
        ref.current.dataset.density=document.documentElement.dataset.density??"Standar";
      }
      const pause = document.documentElement.dataset.motion === "reduce";
      const motion = root?.querySelector(".motion");
      if (motion) {
        motion.textContent = pause ? "\u25b6" : "\u2161";
        motion.setAttribute(
          "aria-label",
          pause ? "Aktifkan animasi" : "Jeda animasi",
        );
        motion.setAttribute("title", motion.getAttribute("aria-label")!);
      }
      ref.current?.classList.toggle("paused", pause);
    };
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-motion","data-density","data-theme"],
    });
    sync();
    return () => observer.disconnect();
  }, [root, page]);
  useLayoutEffect(() => {
    const host = ref.current!;
    host.dataset.theme = String(
      ["Prism", "Lagoon", "Sunset"].indexOf(
        document.documentElement.dataset.theme ?? "Prism",
      ),
    );
    setRoot(host.shadowRoot ?? host.attachShadow({ mode: "open" }));
  }, []);
  useEffect(() => {
    const close = () => setDrawer(false);
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("resize", close);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("resize", close);
      window.removeEventListener("keydown", escape);
    };
  }, []);
  useLayoutEffect(() => {
    if (!root) return;
    const b = root.querySelector(".fold");
    b?.setAttribute(
      "aria-expanded",
      String(innerWidth <= 1000 ? drawer : !compact),
    );
  }, [compact, drawer, root, page]);
  useEffect(() => setDrawer(false), [page]);
  return (
    <>
      <div
        ref={ref}
        id="prism"
        data-page={page}
        style={{ display: "block", height: "100%", minWidth: 0 }}
      >
        <div
          id="group-sidebar"
          slot="groups"
          onClick={(e) => {
            if ((e.target as Element).closest("li button:not([aria-label])"))
              setDrawer(false);
          }}
        />
        {page===9?<div className="studio-native" slot="advanced-settings">{children}</div>:!standalone && !doc && !project && children}
        {root &&
          createPortal(
            <>
              <style>
                {css +
                  `
    :host{display:block}.frame{min-height:0}slot{min-width:0} .side{flex-shrink:0}
    .content{min-width:0;flex:1;overflow:auto;height:100%}
    footer button{padding:0;border:0;background:none;color:inherit;font:inherit;letter-spacing:inherit}
    .side .groups:empty{display:none} .side .groups:has(slot){overflow:auto;min-height:0;flex:1}.side .groups:has(slot)~.fill{display:none}.side:has(slot)>.navlink,.side:has(slot)>em{flex-shrink:0}
    :host([data-density=Ringkas]) .line{padding-block:5px}:host([data-density=Ringkas]) .box{padding:12px}:host([data-density=Ringkas]) main{padding-block:12px}
    .hero h1,.line .fill{overflow-wrap:anywhere}
    .side:has(slot)>.navlink{height:42px;min-height:42px}
    .side .groups:has(slot){flex:0 0 auto;overflow:visible}
    .side:has(slot){overflow-y:auto}
    .form-fields label,.builder label{display:block;margin:10px 0}
    .form-fields :is(input:not([type=checkbox]),textarea,select),.builder :is(input:not([type=checkbox]),textarea,select){display:block;width:100%;margin-top:6px}
    .roster{max-height:28vh;overflow:auto}.roster label{margin:4px}
    .builder form{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(410px,100%),1fr));gap:20px}
    .builder fieldset{border:1px solid var(--b);border-radius:14px;margin:0;min-width:0}
    .builder button[type=submit]{background:linear-gradient(120deg,#a271ff,#6245ff);font-weight:700}
    .box button[aria-pressed=true]{outline:2px solid #61eaca}
    @media(max-width:600px){main .row,main .line{flex-wrap:wrap}main input,main textarea,main select{max-width:100%}}
    `}
              </style>
              <div
                className={
                  (compact ? "compact " : "") + (drawer ? "drawer" : "")
                }
                onClick={(e) => {
                  const motion = (e.target as Element).closest(".motion");
                  if (
                    motion ||
                    (e.target as Element).closest<HTMLElement>("[data-action]")
                      ?.dataset.action === "motionSwitch()"
                  ) {
                    const pause =
                      document.documentElement.dataset.motion !== "reduce";
                    localStorage.setItem(
                      "kiln.motion",
                      pause ? "reduce" : "system",
                    );
                    document.documentElement.dataset.motion = pause
                      ? "reduce"
                      : "system";
                    return;
                  }
                  const button = (e.target as Element).closest<HTMLElement>(
                    "[data-action]",
                  );
                  if (!button) {
                    if ((e.target as Element).matches(".frame"))
                      setDrawer(false);
                    return;
                  }
                  const action = button.dataset.action!;
                  if (action === "fold()") {
                    if (innerWidth <= 1000) setDrawer(!drawer);
                    else {
                      localStorage.setItem("kiln.compact", String(!compact));
                      setCompact(!compact);
                    }
                    return;
                  }
                  setDrawer(false);
                  if (action === "menu()") menu();
                  if (action === "profile()") go(49);
                  if (action.startsWith("theme(")) {
                    const k = Number(action[6]);
                    const theme = ["Prism", "Lagoon", "Sunset"][k];
                    if (theme) {
                      document.documentElement.dataset.theme = theme;
                      localStorage.setItem("kiln.theme", theme);
                      ref.current!.dataset.theme = String(k);
                    }
                  }
                  if (action === "inspectChat()") inspect();
                  if (action === "copyStyle()") {
                    const label=button.textContent;
                    const style=getComputedStyle(button);
                    const rules=["background","color","padding","border","border-radius","font"]
                      .map(key=>key+": "+style.getPropertyValue(key)+";").join("\n");
                    void navigator.clipboard.writeText(rules).then(
                      ()=>{button.textContent="CSS disalin";},
                      ()=>{button.textContent="Gagal menyalin";}
                    ).finally(()=>setTimeout(()=>{button.textContent=label;},1400));
                  }
                  if (/^go\(\d+\)$/.test(action))
                    go(Number(action.slice(3, -1)));
                }}
              >
                <section id={"p" + page} className="current">
                  <header dangerouslySetInnerHTML={markup(row.header)} />
                  <div className="frame">
                    <nav
                      className="side"
                      aria-label="Navigasi"
                      dangerouslySetInnerHTML={
                        page === 0
                          ? {
                              __html: markup(pages[0].side).__html.replace(
                                '<div class="groups"></div>',
                                '<div class="groups"><slot name="groups"></slot></div>',
                              ),
                            }
                          : markup(row.side)
                      }
                    />
                    {page===9?<SettingsPanel/>:doc ? (
                      <main
                        key={page}
                        dangerouslySetInnerHTML={{
                          __html: doc.replaceAll("__KILN__", logo),
                        }}
                      />
                    ) : (
                      (project ?? (
                        <div className="content">
                          <slot />
                        </div>
                      ))
                    )}
                  </div>
                  <footer>
                    <button onClick={inspect} title="Runtime Inspector" aria-label={`Inspector · ${mode}`}>
                      {layout.parts[row.footer].split("<div")[0].trimEnd().replace("LOKAL", mode === "local" ? "LOKAL" : mode === "hybrid" ? "HIBRIDA" : "CLOUD")}
                    </button>
                    <div className="fill" />
                    {layout.parts[row.footer].split("</div>").pop()}
                  </footer>
                </section>
              </div>
            </>,
            root,
          )}
      </div>
      {standalone && <div className="workspace-surface">{children}</div>}
    </>
  );
}
export const Wave = () => (
  <>
    <Ribbon />
    <div
      style={{ display: "contents" }}
      dangerouslySetInnerHTML={{ __html: layout.wave }}
    />
  </>
);
