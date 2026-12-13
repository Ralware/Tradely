import { workspaces } from './workspaces';

export function WorkspaceLoading({ pathname }: { pathname: string }) {
  const label = workspaces.find(({ to }) => to === pathname)?.label ?? 'workspace';
  return (
    <div className="app-page workstation-loading" role="status">
      <span className="sr-only">Loading {label}</span>
      <div className="workstation-placeholder" aria-hidden="true" data-workspace={pathname.slice(1)}>
        <div className="skeleton-block workstation-placeholder-title" />
        <div className="workstation-placeholder-toolbar">
          <div className="skeleton-block" /><div className="skeleton-block" /><div className="skeleton-block" />
        </div>
        <div className="workstation-placeholder-panel">
          {Array.from({ length: 6 }, (_, row) => <div key={row} className="workstation-placeholder-row"><div className="skeleton-block" /></div>)}
        </div>
      </div>
    </div>
  );
}
