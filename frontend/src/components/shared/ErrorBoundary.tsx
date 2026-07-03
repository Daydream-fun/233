import { Component, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex items-center justify-center h-screen bg-background text-on-surface">
          <div className="flex flex-col items-center gap-4">
            <span className="font-data-lg text-data-lg text-kill">页面加载异常</span>
            <span className="font-data-sm text-data-sm text-on-surface-variant">请刷新重试</span>
            <button
              onClick={() => window.location.reload()}
              className="px-4 py-2 border border-primary text-primary font-data-sm text-data-sm hover:bg-primary hover:text-on-primary transition-colors"
            >
              刷新页面
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}