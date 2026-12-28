import type { ReactNode } from "react";

/** Who made the data, and what happens with the visitor's. It works without signing in. */
export function Credits() {
  return (
    <main className="page">
      <a href="#">Back to the map</a>
      <h1>Credits and privacy</h1>

      <h2>What TerraScan is</h2>
      <p>
        TerraScan maps burned ground from satellite images with 10 m pixels. It supports decisions.
        It does not replace an official damage assessment, and it cannot say whether one building
        was hit.
      </p>

      <h2>Data</h2>
      <dl>
        <Source name="Satellite images">
          Contains modified Copernicus Sentinel data (Sentinel-1 and Sentinel-2), under the{" "}
          <Out to="https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice">
            Copernicus Sentinel terms
          </Out>
          . Found through the Microsoft Planetary Computer. The Sentinel-1 images were corrected for
          terrain by Catalyst, under{" "}
          <Out to="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</Out>.
        </Source>
        <Source name="Buildings and roads">
          © <Out to="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</Out>, and
          Microsoft building footprints. Both are under the{" "}
          <Out to="https://opendatacommons.org/licenses/odbl/1-0/">Open Database License</Out>. If
          you share the buildings and roads of a result, that licence applies to them too.
        </Source>
        <Source name="Known fires">
          National Burned Area Composite and Canadian National Fire Database, Natural Resources
          Canada, under the{" "}
          <Out to="https://open.canada.ca/en/open-government-licence-canada">
            Open Government Licence – Canada
          </Out>
          .
        </Source>
        <Source name="Land cover">
          © ESA WorldCover project 2021. Contains modified Copernicus Sentinel data (2021) processed
          by the ESA WorldCover consortium, under{" "}
          <Out to="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</Out>.
        </Source>
        <Source name="Background map">
          Canada Base Map, Natural Resources Canada, under the{" "}
          <Out to="https://open.canada.ca/en/open-government-licence-canada">
            Open Government Licence – Canada
          </Out>
          .
        </Source>
        <Source name="Satellite background">
          <Out to="https://cloudless.eox.at">EOxCloudless</Out> by EOX IT Services GmbH (Contains
          modified Copernicus Sentinel data 2024), under{" "}
          <Out to="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</Out>, so not
          for commercial use. The images are from 2024 and do not show later fires.
        </Source>
        <Source name="Hills in 3D">
          <Out to="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">
            Terrain Tiles
          </Out>{" "}
          by Mapzen, from the open data programme of Amazon Web Services. Canada terrain data
          contains information licensed under the Open Government Licence – Canada. Hills are drawn
          twice as high as they are.
        </Source>
        <Source name="Typeface">
          National Park, under the <Out to="https://openfontlicense.org">SIL Open Font License</Out>.
        </Source>
      </dl>

      <h2>Privacy</h2>
      <ul>
        <li>
          The background map comes straight from Natural Resources Canada. Their server sees your IP
          address and which part of the map you look at.
        </li>
        <li>
          The satellite background comes straight from EOX IT Services in Austria. Their server sees
          the same, but only while you choose that background.
        </li>
        <li>
          The heights for the 3D map come straight from Amazon Web Services in the United States.
          Their server sees the same, but only while the map is in 3D or tilted.
        </li>
        <li>
          Accounts are kept by Microsoft Entra External ID. You sign in on Microsoft’s page, which uses
          its own cookies. Microsoft has your name, email address and password, and your city, province
          or state and country if you add them. TerraScan never sees your password.
        </li>
        <li>
          If you add a birthday, a phone number or a picture to your profile, TerraScan keeps them in
          its own database. Only you see them, and you can remove them on your profile page. The
          picture is made small in your browser, without hidden details such as where it was taken.
        </li>
        <li>
          If you sign in with Google instead, Google learns that you use TerraScan, and gives your name
          and email address to Microsoft.
        </li>
        <li>
          While you are signed in, this browser tab remembers it. That ends when you sign out or close
          the tab.
        </li>
        <li>
          TerraScan keeps the areas that you analyse, their dates and their results. Only you can
          open them.
        </li>
        <li>
          You can delete your account on your profile page. TerraScan then deletes your maps, areas
          and details at once, and the files of your maps soon after. Copies in our backups are gone after 7
          days. We delete your sign-in at Microsoft within 30 days, and Microsoft keeps it for another
          30 days before it is gone.
        </li>
        <li>
          Buildings and roads have no addresses and no names of people, here or in our database.
        </li>
        <li>There is no advertising and no tracking, and TerraScan itself sets no cookies.</li>
      </ul>
    </main>
  );
}

function Source({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Out({ to, children }: { to: string; children: string }) {
  return (
    <a href={to} rel="noreferrer">
      {children}
    </a>
  );
}
