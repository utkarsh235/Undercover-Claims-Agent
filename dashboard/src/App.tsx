import { Link, NavLink, Route, Routes, useLocation } from "react-router";
import { ClaimPage } from "./ClaimPage";
import { ErrorBoundary } from "./ErrorBoundary";
import { InstructionsPage } from "./InstructionsPage";
import { QueuePage } from "./QueuePage";

export function App() {
  const { pathname } = useLocation();
  return (
    <div className="app">
      <header className="header">
        <Link to="/" className="brand">
          UnderCover <span className="tagline">Claims desk</span>
        </Link>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Queue
          </NavLink>
          <NavLink to="/instructions">Agent instructions</NavLink>
        </nav>
      </header>
      <main>
        <ErrorBoundary key={pathname}>
          <Routes>
            <Route path="/" element={<QueuePage />} />
            <Route path="/claims/:claimId" element={<ClaimPage />} />
            <Route path="/instructions" element={<InstructionsPage />} />
            <Route path="*" element={<p>This page does not exist.</p>} />
          </Routes>
        </ErrorBoundary>
      </main>
    </div>
  );
}
