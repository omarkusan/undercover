import type { ReactNode } from "react";

/** The top of every page: what it is, its status if it has one, what it's for,
 * and its actions. */
export function PageHeader({
  title,
  status,
  intro,
  actions,
}: Readonly<{
  title: ReactNode;
  status?: ReactNode;
  intro?: ReactNode;
  actions?: ReactNode;
}>) {
  return (
    <header className="page-header">
      <div>
        <div className="page-title">
          <h1>{title}</h1>
          {status}
        </div>
        {intro && <p className="page-intro">{intro}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

/** What shows while a page or panel loads, taking the space its content will. */
export function Loading({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p role="status" className="loading">
      {children}
    </p>
  );
}

/** Something that went wrong, and what to do next. */
export function Problem({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <p role="alert" className="alert">
      {children}
    </p>
  );
}

/** Nothing to show yet, and what will fill the space. */
export function Empty({ children }: Readonly<{ children: ReactNode }>) {
  return <p className="empty">{children}</p>;
}
