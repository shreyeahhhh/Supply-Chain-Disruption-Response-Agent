import { useIdentity } from "@/auth/IdentityProvider";
import { OverviewPage } from "./OverviewPage";

export function OverviewRoute() {
  const { user } = useIdentity();
  return user ? <OverviewPage user={user} /> : null;
}
