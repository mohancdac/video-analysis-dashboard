import { Component, type ErrorInfo, type ReactNode } from "react";
import { Banner } from "./Banner";
import { Button } from "./Button";

/**
 * Keeps one broken panel from taking the console down with it.
 *
 * React's answer to an uncaught error during render is to unmount the whole tree, so without
 * this a single bad field reads as the application disappearing — no message, no way back, and
 * nothing to report. That happened: a graph node mapping called a string method on an object
 * and the entire Dashboard went blank a second after the button was pressed.
 *
 * A class, because there is still no hook form of `componentDidCatch`.
 */
interface Props {
  children: ReactNode;
  /** What failed, in the words of the person reading it — "the network graph". */
  what: string;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Kept in the console, where a developer can find it. Deliberately not sent anywhere:
    // this page holds evidence, and an error string can carry a channel name or a handle.
    console.error(`${this.props.what} failed:`, error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="space-y-3">
        <Banner tone="error">
          <span className="font-semibold">{this.props.what} could not be drawn.</span> The rest
          of this page is unaffected and its numbers are still good. The fault is in the
          console, not in the data. The details are in the browser's developer console.
          <div className="mt-1 font-mono text-xs opacity-80">{this.state.error.message}</div>
        </Banner>
        <Button onClick={() => this.setState({ error: null })}>Try again</Button>
      </div>
    );
  }
}
