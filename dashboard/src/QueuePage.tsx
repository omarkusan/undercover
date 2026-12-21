import { api } from "./api";
import { DispatchPanel } from "./DispatchPanel";
import { STATES, day, decisionLabels, money, words } from "./format";
import { Empty, Loading, PageHeader, Problem } from "./Page";
import { RunPanel } from "./RunPanel";
import { StatusChip } from "./StatusChip";
import { useData } from "./useData";

export function QueuePage() {
  const { data: claims, failed } = useData(api.claims, true);

  return (
    <>
      <PageHeader
        title="Claims queue"
        intro="Every claim and where it stands. A dispatch has the claim agents work the waiting claims, and a payout over the approval limit waits here for a senior handler to sign it off."
      />
      {failed && (
        <Problem>
          The claims can't be loaded right now. Check that the backend is
          running; the page keeps trying.
        </Problem>
      )}
      {!claims && !failed && <Loading>Loading the claims</Loading>}
      {claims?.length === 0 && (
        <Empty>
          No claims yet. Run npm run reset to seed the claims, then reload this
          page.
        </Empty>
      )}
      {claims && claims.length > 0 && (
        <>
          <ul className="tiles" aria-label="Claims by state">
            {STATES.map((status) => (
              <li key={status} className="panel tile">
                <span className="tile-count">
                  {claims.filter((claim) => claim.status === status).length}
                </span>{" "}
                <span>
                  <StatusChip status={status} />
                </span>
              </li>
            ))}
          </ul>
          <DispatchPanel />
          <section className="panel table-scroll" aria-labelledby="claims">
            <h2 id="claims">Claims</h2>
            <table>
              <thead>
                <tr>
                  <th scope="col">Claim</th>
                  <th scope="col">Customer</th>
                  <th scope="col">Type</th>
                  <th scope="col">Submitted</th>
                  <th scope="col" className="number">
                    Claimed
                  </th>
                  <th scope="col">State</th>
                  <th scope="col">Decision</th>
                  <th scope="col" className="number">
                    Payout
                  </th>
                </tr>
              </thead>
              <tbody>
                {claims.map((claim) => (
                  <tr key={claim.claim_id}>
                    <td className="mono">
                      <a href={`#/claims/${claim.claim_id}`}>
                        {claim.claim_id}
                      </a>
                    </td>
                    <td className="name">{claim.customer_name}</td>
                    <td>{words(claim.claim_type)}</td>
                    <td className="mono">{day(claim.submitted_on)}</td>
                    <td className="number">{money(claim.amount_claimed)}</td>
                    <td>
                      <StatusChip status={claim.status} />
                    </td>
                    <td>{claim.decision && decisionLabels[claim.decision]}</td>
                    <td className="number">
                      {claim.payout !== null && money(claim.payout)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <RunPanel />
        </>
      )}
    </>
  );
}
