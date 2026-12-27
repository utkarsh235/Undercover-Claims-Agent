import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  failed: boolean;
}

// Keeps one page's rendering error from blanking the whole dashboard.
export class ErrorBoundary extends Component<Props, State> {
  override state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  override componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("The page failed to render", error, info.componentStack);
  }

  override render() {
    if (this.state.failed) {
      return (
        <p role="alert">
          Something went wrong on this page. Reload it to try again.
        </p>
      );
    }
    return <>{this.props.children}</>;
  }
}
