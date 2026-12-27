import { App } from "../App";
import { Credits } from "../pages/Credits";
import { useRoute } from "../route";
import { FinishAccount } from "./FinishAccount";
import { useSession } from "./session";
import { Visitor } from "./Visitor";

/** The app for somebody who is signed in, and what it can do for everybody else. */
export function Gate() {
  const session = useSession();
  const route = useRoute();
  if (session.state === "in" || session.state === "off") return <App />;
  if (route.page === "credits") return <Credits />;
  if (session.state === "unnamed") return <FinishAccount profile={session.profile} />;
  return <Visitor starting={session.state === "starting"} notice={session.state === "out" ? session.notice : null} />;
}
