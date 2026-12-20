# ADR 0016: Build the fire catalogue from web services, with dates from two sources

- Status: Accepted
- Date: 2026-12-20
- Spec: §6.1 (sources), §6.2 (fire selection), §11 (`fires` table)

## Context

Each fire needs a perimeter, an ecozone, a start date and an end date. The dates set the pre and post image windows, so a wrong date gives wrong images. No single source has all four.

The sources were compared for 2017 to 2025. The numbers below are for the 4,681 NBAC fires between 1 and 2,000 km².

- **One fire, several rows.** NBAC splits a fire at province and park borders. The pieces share a `gid`.
- **NBAC start dates can be wrong.** NBAC merges fires that touch. The Kingston record starts on 7 May 2025, because it includes the May fire at Adam's Cove. CNFDB has 3 August.
- **CNFDB dates can be wrong too.** One NL fire is dated 6 January 2023, but the first hotspot is from 3 June.
- **"Out" is late.** The agencies' end date is when a fire is declared out. The median is 29 days after the last satellite hotspot. A post window that starts there misses the first month.
- **CNFDB and NBAC have no common ID.** A CNFDB point within 1 km, in the same year and with at most 2 times the size, exists for 74% of the fires.

NBAC and CNFDB are both served by the Natural Resources Canada fire service, and the ecozones by Agriculture and Agri-Food Canada. For 2017 to 2025 the service has the same NBAC records as the download files.

## Decision

- Read all three sources from their web services. No files are downloaded by hand. The build stops if a service returns fewer records than it reports.
- Merge NBAC rows that share a `gid` into one fire.
- Match a CNFDB fire to an NBAC fire by place (1 km), year and size (at most 2 times apart). The closest size wins, and each CNFDB fire is used once.
- **Start date:** CNFDB report date. Without a match, the earliest NBAC start date.
- **End date:** last satellite hotspot, then the NBAC agency end date, then the CNFDB out date. The first one that is not before the start date is used.
- A date outside the fire year is ignored.
- Set `dates_disagree` when the CNFDB and NBAC start dates are more than 14 days apart. Fire selection (T-2.2) must check these fires before using them.
- The ecozone is the one at the fire's centroid, or the nearest one when the centroid is just off the mapped coast.
- CNFDB fires that are not near any NBAC fire of that year are added as points, without a perimeter. They are never used for labels.

## Alternatives considered

- **NBAC dates only:** simpler. Rejected: Kingston would start three months early.
- **CNFDB dates only:** rejected: 26% of the fires have no match, and the out date is too late.
- **Agency out date as the end:** the spec's original source. Rejected for the one-month delay.
- **Download the yearly files:** works offline and cannot change between runs. Rejected: about 500 MB to fetch and manage by hand.
- **CNFDB polygons:** perimeters for the fires NBAC lacks. Rejected: a 742 MB download, and labels use NBAC only.

## Consequences

- Anyone can rebuild the catalogue with one command and an internet connection.
- The services can change. `source_version` records the NBAC release. Fires used for training are frozen in `config/splits.toml` (T-2.5), and a rebuild after that must not change them.
- The service lists only CNFDB fires of 200 ha and more. Smaller NBAC fires get NBAC dates.
- Hotspots can miss the last days of a fire under cloud or at low intensity, so an end date can be a few days early.
- Revisit if the service is retired, or if T-2.2 finds many fires with wrong windows.
