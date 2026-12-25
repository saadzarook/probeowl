// Author: @SaadZarook
import { Button } from "./ui";
import { Navigate, Route, Routes } from "react-router-dom";
import { usePlugins } from "./api/usePlugins";
import { StartPage } from "./components/DemoBanner";
import { Shell } from "./components/Shell";
import { AddConnectionPage } from "./pages/AddConnectionPage";
import { ConnectorsPage } from "./pages/ConnectorsPage";
import { FirstRunPage } from "./pages/FirstRunPage";
import { InspectPage } from "./pages/InspectPage";
import { KnowledgeBasePage } from "./pages/KnowledgeBasePage";
import { EntityGraphPage, NewEntityPage } from "./pages/NewEntityPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { ProbeEditorPage } from "./pages/ProbeEditorPage";
import { AuditPage } from "./pages/AuditPage";
import { RunsPage } from "./pages/RunsPage";
import { TablesPage } from "./pages/TablesPage";
import { ValidatePage } from "./pages/ValidatePage";
import { pluginScreens, type PluginScreen } from "./plugins";
import { healthItem, navItems, type NavItem } from "./routes";
import { SelectionProvider } from "./selection";

/** A plugin's screen, which does not exist while the plugin is off. */
function PluginPage({ screen }: { screen: PluginScreen }) {
  const plugins = usePlugins();
  if (plugins.isPending) return <p aria-busy="true">Loading…</p>;
  if (plugins.isError) {
    return (
      <div className="error-state" role="alert">
        <p>{plugins.error.message}</p>
        <Button type="button" onClick={() => void plugins.refetch()}>
          Retry
        </Button>
      </div>
    );
  }
  if (!plugins.data.some((p) => p.name === screen.plugin)) return <Navigate to="/inspect" replace />;
  return <>{screen.element}</>;
}

function pageFor(item: NavItem) {
  if (item.path === "/inspect") return <InspectPage item={item} />;
  if (item.path === "/validate") return <ValidatePage item={item} />;
  if (item.path === "/probes") return <ProbeEditorPage item={item} />;
  if (item.path === "/tables") return <TablesPage item={item} />;
  if (item.path === "/knowledge-base") return <KnowledgeBasePage item={item} />;
  if (item.path === "/connectors") return <ConnectorsPage item={item} />;
  if (item.path === "/runs") return <RunsPage item={item} />;
  if (item.path === "/audit") return <AuditPage item={item} />;
  return <PlaceholderPage item={item} />;
}

/** Routes: every menu entry has its screen. Health, not built yet, keeps its address and says so. */
export function App() {
  return (
    <SelectionProvider>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<StartPage />} />
          {navItems.map((item) => (
            <Route key={item.path} path={item.path} element={pageFor(item)} />
          ))}
          <Route path={healthItem.path} element={<PlaceholderPage item={healthItem} />} />
          <Route path="/probes/new-entity" element={<NewEntityPage />} />
          <Route path="/probes/entities/:entity" element={<EntityGraphPage />} />
          <Route path="/setup" element={<FirstRunPage />} />
          <Route path="/connectors/new" element={<AddConnectionPage />} />
          {pluginScreens.map((screen) => (
            <Route key={screen.path} path={screen.path} element={<PluginPage screen={screen} />} />
          ))}
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </SelectionProvider>
  );
}
