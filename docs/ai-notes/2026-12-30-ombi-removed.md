# Ombi removed (2026-12-30)

The owner asked to remove Ombi. It was added in PR 239 (note 2026-12-13-ombi.md) as a music request portal, but it is a
general request app like Jellyseerr, and its music search depends on MusicBrainz directly, which often answers
"server busy" from the home connection (Starlink shares public addresses), so artist searches showed only movies.

Removed here: `platform/ombi` (ArgoCD Application) and `configs/media-apps/ombi` (Deployment, Service, Ingress, PVC
`ombi-config` on Longhorn, 2 Gi). ArgoCD prunes the app and its resources, including the PVC, after merge. Its last
Longhorn backups stay in the backup store until Longhorn's retention removes them.

Removed elsewhere: AdGuard record and heimdall probe (infra-ansible), status page entries (heimdall-status),
pfSense DNS host override alias `ombi`.

Music requests: use Lidarr's own search (Library, Add New) until a music request app is chosen.
