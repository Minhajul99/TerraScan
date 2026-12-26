import { useMemo, useState } from "react";

import { Problem } from "../api/Problem";
import type { Assets, Explanation, Job, LayerList, Severity } from "../api/types";
import { useApi } from "../api/useApi";
import { useJob } from "../api/useJob";
import { useSend } from "../api/useSend";
import { boundsOf } from "../map/bounds";
import { MapView } from "../map/MapView";
import type { Square } from "../map/resultLayers";
import { Facts } from "../Facts";
import { Sheet } from "../Sheet";
import { StepHeading } from "../StepHeading";
import { TermTip } from "../Tip";
import { Tabs } from "../Tabs";
import { day } from "../words";
import { AffectedAssets } from "./AffectedAssets";
import { BurnedArea } from "./BurnedArea";
import { coloursOf } from "./colours";
import { type Asked, ExplainPanel } from "./ExplainPanel";
import { ForestCard } from "./ForestCard";
import { Here } from "./Here";
import { MapKey } from "./MapKey";
import { Progress } from "./Progress";
import { PropertyCard } from "./PropertyCard";
import { RecoveryPanel } from "./RecoveryPanel";
import { Summary } from "./Summary";

type Tab = "area" | "assets" | "recovery" | "explain";

const HIGH = 4;
const BURNED_UNKNOWN = 5; // from radar, which the severity model does not see

interface Props {
  id: string;
  title: string;
  onBack: () => void;
}

/** One analysis: how far it is, and then its results. */
export function JobPage({ id, title, onBack }: Props) {
  const { job, problem, lost } = useJob(id);
  const ready = job?.status === "succeeded" || job?.status === "partial";
  const [tab, setTab] = useState<Tab>("area");
  const [chosen, setChosen] = useState<string | null>(null);
  const [marking, setMarking] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [asked, setAsked] = useState<Asked>({ tile: null, severity: HIGH });

  const layers = useApi<LayerList>(ready ? { path: `/jobs/${id}/layers` } : null);
  const severity = useApi<Severity>(ready ? { path: `/jobs/${id}/severity` } : null);
  const assets = useApi<Assets>(ready ? { path: `/jobs/${id}/assets` } : null);
  const explaining = useSend<Explanation>();

  const colours = useMemo(() => coloursOf(layers.data), [layers.data]);
  const layerOf = (name: string) => layers.data?.layers.find((layer) => layer.name === name);
  // The pink of an explanation is easier to read on the photo than on the severity colours.
  const shown =
    layerOf(chosen ?? (tab === "explain" ? "after" : "best")) ?? layers.data?.layers[0];
  const photo = layerOf("before");
  const comparable = photo !== undefined && shown?.name !== "before";
  // The photos cover whole squares, which reach further than the burned area.
  const bounds = useMemo(
    () =>
      job && boundsOf({ type: "Polygon", coordinates: job.tiles.map(({ outline }) => outline) }),
    [job],
  );

  const picture = useMemo(() => (shown && bounds ? { layer: shown, bounds } : null), [shown, bounds]);
  const before = useMemo(
    () => (comparing && comparable && bounds ? { layer: photo, bounds } : null),
    [comparing, comparable, photo, bounds],
  );
  const squares = useMemo(
    () => (job ? squaresOf(job, ready, tab === "explain" ? asked.tile : undefined) : undefined),
    [job, ready, tab, asked.tile],
  );

  const marked = marking && tab !== "explain" ? (assets.data?.assets ?? null) : null;

  const tabs: { name: Tab; title: string }[] = [
    { name: "area", title: "Severity" },
    { name: "assets", title: "Buildings" },
    { name: "recovery", title: "Recovery" },
  ];
  if (job?.sev_model_version) tabs.push({ name: "explain", title: "Reasons" });

  const panel = (
    <section aria-labelledby="job">
      <StepHeading id="job" focus onBack={onBack}>
        {title}
      </StepHeading>
      {!job && !problem && <p role="status">Loading the map…</p>}
      {lost && problem && (
        <div role="alert" className="problem">
          <p>{problem.message}</p>
        </div>
      )}
      {!lost && problem && <p role="status">{problem.message} Trying again…</p>}
      {job?.status === "failed" && (
        <div role="alert" className="problem">
          <p>{job.message}</p>
        </div>
      )}
      {job && !ready && job.status !== "failed" && (
        <>
          <Progress job={job} />
          <p className="hint">
            This takes a few minutes. You can close the page and open the same address later.
          </p>
        </>
      )}
      {job && ready && (
        <>
          <Summary severity={severity.data} disclaimer={job.disclaimer} />
          {severity.data && (
            <ForestCard
              severity={severity.data}
              colours={colours}
              alone={layerOf("forest") ? shown?.name === "forest" : null}
              onAlone={(alone) => {
                setChosen(alone ? "forest" : null);
              }}
            />
          )}
          {assets.data && (
            <PropertyCard
              assets={assets.data}
              land={severity.data?.land ?? []}
              marked={marked !== null}
              onMark={setMarking}
            />
          )}
          {tab !== "explain" && (
            <p className="hint">Click a place on the map to see what was found there.</p>
          )}
          {job.tiles_failed > 0 && (
            <p>
              {job.tiles_failed} of {job.tiles_total} squares did not work. The map has a gap there.
            </p>
          )}
          {job.season_mismatch && (
            <p>
              The images are from different seasons, so some of the change can be normal for the time
              of year.
            </p>
          )}
          <Tabs label="Results" tabs={tabs} open={tab} onOpen={setTab}>
            {tab === "area" && (
              <>
                {severity.error && <Problem error={severity.error} retry={severity.retry} />}
                {severity.loading && <p role="status">Loading the areas…</p>}
                {severity.data && <BurnedArea severity={severity.data} colours={colours} />}
              </>
            )}
            {tab === "assets" && (
              <>
                {assets.error && <Problem error={assets.error} retry={assets.retry} />}
                {assets.loading && <p role="status">Loading the buildings and roads…</p>}
                {assets.data && <AffectedAssets found={assets.data} />}
              </>
            )}
            {tab === "recovery" && <RecoveryPanel jobId={id} colours={colours} />}
            {tab === "explain" && (
              <ExplainPanel
                tiles={job.tiles.filter(({ status }) => status === "done")}
                classes={(layerOf("best")?.legend ?? []).filter((c) => c.value !== BURNED_UNKNOWN)}
                asked={asked}
                onAsked={setAsked}
                sender={explaining}
                onSend={() => {
                  explaining.send({
                    path: `/jobs/${id}/explain`,
                    body: { tile_id: asked.tile, class_id: asked.severity },
                  });
                }}
              />
            )}
          </Tabs>
          <Origin job={job} />
        </>
      )}
    </section>
  );

  return (
    <Sheet
      step={3}
      panel={panel}
      map={
        <>
          <MapView
            outline={job?.geometry ?? null}
            focus={job?.geometry ?? null}
            picture={picture}
            before={before}
            {...(squares ? { squares } : {})}
            onSquare={(tile) => {
              if (tab === "explain") setAsked({ ...asked, tile });
            }}
            describe={
              layers.data && tab !== "explain"
                ? (place) => <Here place={place} layers={layers.data?.layers ?? []} />
                : null
            }
            assets={marked}
            heat={tab === "explain" ? (explaining.data ?? null) : null}
          />
          {layers.error && <Problem error={layers.error} retry={layers.retry} />}
          {layers.data && shown && (
            <MapKey
              layers={layers.data.layers}
              shown={shown}
              marked={(marked?.features.length ?? 0) > 0}
              onShow={setChosen}
              comparing={comparable ? comparing : null}
              onCompare={setComparing}
            />
          )}
        </>
      }
    />
  );
}

/** While it runs: all squares. Later only the gaps, or the ones to explain when tile is given. */
function squaresOf(job: Job, ready: boolean, tile: string | null | undefined): Square[] {
  if (!ready) return job.tiles;
  if (tile === undefined) return job.tiles.filter(({ status }) => status === "failed");
  return job.tiles
    .filter(({ status }) => status === "done")
    .map(({ tile_id, outline }) => ({
      tile_id,
      outline,
      status: "plain",
      selected: tile_id === tile,
    }));
}

/** Where the result comes from. */
function Origin({ job }: { job: Job }) {
  return (
    <section aria-labelledby="origin">
      <div className="heading">
        <h3 id="origin">Where this map comes from</h3>
        <TermTip term="newest" />
      </div>
      <Facts
        rows={[
          ["Newest optical image", job.s2_newest && day(job.s2_newest)],
          ["Newest radar image", job.s1_newest && day(job.s1_newest)],
        ]}
      />
      <details>
        <summary>Models and version</summary>
        <Facts
          rows={[
            ["Severity model", job.sev_model_version],
            ["Radar model", job.sar_model_version],
            ["Image processing", job.pipeline_version],
          ]}
        />
      </details>
    </section>
  );
}
