# GCV Docker Compose
This repository contains files for running the [Genome Context Viewer (GCV)](https://github.com/legumeinfo/gcv) and the [microservices it depends on](https://github.com/legumeinfo/microservices) with Docker Compose.

For the federated portal, clone this repository with its GCV and microservices submodules. For a single-instance deployment using prebuilt images, use an archive from the [Releases page](https://github.com/legumeinfo/gcv-docker-compose/releases).

To clone with submodules:
```console
git clone --recurse-submodules https://github.com/legumeinfo/gcv-docker-compose.git
```


## Quick start with one federated GCV

One GCV at `/` searches the datasets in `instances.yaml`. Each key is the GCV source ID,
Compose project name, API path segment, and directory name under `data/`. Use lowercase
letters and digits with single hyphens between words. Choose stable IDs because users
share links containing them. The optional `name` is the label shown in the Source column.

Install Python 3 with PyYAML (for example, the Debian package `python3-yaml`) and Docker
Compose. From a checkout with its submodules initialized:

```sh
git submodule update --init gcv microservices
cp instances.legumeinfo.yaml instances.yaml
cp .env.example .env
```

`instances.legumeinfo.yaml` is the Legume Information System's production inventory.
Edit your copy to list the datasets you serve. For example, this entry reads
`data/legsffam3/dump.rdb` and serves its genes at `/api/legsffam3/genes`.

```yaml
instances:
  legsffam3:
    name: LegSF fam3
    redis:
      requireExisting: true
```

Set `DOMAIN` in the top-level `.env` to the public hostname (default `localhost`).
For production, terminate HTTPS at your edge and forward the public Host and paths to
the shared proxy. Unclaimed API paths return HTTP 404.

```sh
./gcvctl portal config   # validate the registry and generate the frontend config
./gcvctl up              # shared proxy, configured instances and root frontend
```

Open the root of the public hostname (locally, `http://localhost/`). This workflow uses Python 3 and Docker Compose and builds the portal from the pinned GCV submodule. Set `GCV_FRONTEND_DIR` to an absolute path to build a different checkout. Source configuration is generated in `federation/generated/config.json`; nginx reads updates on the next browser reload. Run `./gcvctl portal config` after adding, removing or renaming a dataset. Use `./gcvctl portal down` to stop only the frontend.

**Existing hosted backends.** To point the frontend at an already hosted API, set
`publicApi` on its inventory entry to the browser-visible prefix. Use a same-origin path
routed by your edge or an absolute HTTPS URL with CORS support for HTTP and gRPC-Web.
Run `./gcvctl portal` to start just the proxy and frontend.

**Overlapping coverage.** GCV searches gene identifiers and genomic regions across the selected sources. If a gene matches in two databases, the results table displays one row per source. Use the Source column to choose the intended record. Each gene link includes its source ID.

The [dataset registry](federation/datasets.json) maps known source IDs to gene family
bases and reference genes. Keep scientific identifiers such as `legfed_v1_0` exactly as
published. An unregistered source compares only within itself by default. Set
`familyBase` to declare its family namespace. Per-source `geneLinks`, `regionLinks` and
`familyTreeLink` strings override the corresponding URL from the frontend template
(`config/config.json`). An empty string disables that link.

Search covers every enabled dataset by default. Opening a result compares it with sources that share its family base. Selecting references from several bases produces separate groups in the viewer. Family names and gene names can repeat across databases. Source IDs in a gene URL preserve which records were selected. The viewer URL records the analysis settings and selected sources.

After starting the services, run `./gcvctl portal verify http://localhost:18080` (replace the origin for your deployment). This looks up each registered dataset's reference gene through its configured API and checks its exact family assignment. It reports endpoints that fail or return an unexpected family. This is a smoke test for routing and family assignments, and closely related databases can share the same probe.

**Staging check.** Search for a gene present in two sources, open each result, and verify its source and coordinates against the original instance. Refresh each gene URL to check the same record opens again.

## Single-instance quick start
Start by loading some data:
```console
docker-compose -f compose.yml -f compose.prod.yml run redis_loader
```
See the [Loading Data](#loading-data) section for instructions on how to load your own data.

Next, start an instance of GCV and all the microservices it requires with the following command:
```console
docker compose -f compose.yml -f compose.prod.yml --profile all up -d
```
The instance of GCV you just started should be available at [localhost:4200/gcv](http://localhost:4200/gcv).
Try searching for the gene "Glyma.15G255600" to confirm that everything is working.


## Compose Files
This repository provides multiple Compose files: `compose.yml`, `compose.prod.yml`, and `compose.dev.yml`.

### `compose.yml`
**This file contains a base configuration and must be used with `compose.prod.yml` OR `compose.dev.yml` to properly deploy GCV** (see [Understanding multiple Compose files](https://docs.docker.com/compose/extends/#multiple-compose-files) for an explanation of this strategy).
For example:
```console
docker compose -f compose.yml -f compose.prod.yml ...
```

### `compose.prod.yml`
**This is the Compose file to use if you are deploying an instance of GCV.**
It downloads prebuilt Docker images from the [GitHub Container Registry](https://github.com/orgs/legumeinfo/packages) and configures them for use in a production environment, including configuring the [Traefik](https://doc.traefik.io/traefik/) reverse proxy for the microservices (see the [Traefik documentation](https://doc.traefik.io/traefik/https/overview/) if you want to deploy with HTTPS and TLS).

### `compose.dev.yml`
This is the compose file to use if you are a developer.
It builds the GCV and microservice Docker containers locally using the code in the `gcv/` and `microservices/` submodules, respectively.
You must clone the repository with submodules to use this file.


## Compose Profiles
The Compose files define the following [profiles](https://docs.docker.com/compose/profiles/): `gcv`, `services`, `all`, and `redis_loader`.
**At least one profile must be specified when using a Compose file.** For example:
```console
docker compose -f compose.yml -f compose.prod.yml --profile gcv ...
```

### `gcv`
This profile runs just the GCV web app (no microservices).
This should be used if you want your instance of GCV to load data from microservices deployed by another group or if you want to deploy multiple instances of the microservices and have just one GCV web app load data from all of them.

### `services`
This profile runs just the microservices (no GCV web app).
This should be used if you want to deploy the microservices without the GCV web app or if you want to deploy multiple instances of the microservices but only a single instance of the GCV web app.

### `all`
This deploys both the GCV web app and the microservices.
This should be used if you want to deploy an instance of the GCV web app that loads data from only one instance of the microservices.

### `redis_loader`
The microservices load data from a Redis database, which is defined as a service in the Compose files.
The Compose files also define a `redis_loader` service that provides a command-line program for loading data into Redis from a Chado database and/or GFF files.
Although the `redis_loader` profile is used to ensure the Redis service is running when the `redis_loader` service is run, the `redis_loader` service should be run directly since it is a command-line program:
```console
docker compose -f compose.yml -f compose.prod.yml run redis_loader ...
```
See the [Loading Data](#loading-data) section for instructions on how to use this profile to load your own data.


## Loading Data
The compose files use the `data/redis/` directory as the location for the Redis database file.
Redis calls this file `dump.rdb` by default and it will be automatically generated by Redis when you load data.
The `redis_loader` service supports two modes of loading data: command-line and scripting.

### Command-line
In command-line mode, arguments are passed directly to the `redis_loader` service.
For example:
```console
docker compose -f compose.yml -f compose.prod.yml run redis_loader \
    gff \
        --genus Glycine \
        --species max \
        --strain Wm82 \
        --chromosome-gff https://github.com/legumeinfo/microservices/raw/main/tests/data/genome.gff3.gz \
        --gene-gff https://github.com/legumeinfo/microservices/raw/main/tests/data/genes.gff3.gz \
        --gfa https://github.com/legumeinfo/microservices/raw/main/tests/data/gfa.tsv.gz
```
Note that in this example URLs are provided for the GFF and GFA files.
If paths to local files are to be used instead, then a directory containing the files needs to be mounted as a [volume](https://docs.docker.com/storage/volumes/) inside the container and the paths should describe where the files are relative to this volume inside the container.

### Scripting
When the `redis_loader` service starts, it checks the `/docker-entrypoint-initdb.d/` directory inside the container for `.sh` scripts.
**If the Redis database is empty**, these scripts will be automatically executed in alphabetical order.
For convenience, the compose files mount the `data/docker-entrypoint-initdb.d/` directory as the `/docker-entrypoint-initdb.d/` directory inside the container.
This means if there are scripts in the `data/docker-entrypoint-initdb.d/` directory on the host then the `redis_loader` service can be run without any command-line arguments and the scripts will automatically be executed:
```console
docker-compose -f compose.yml -f compose.prod.yml run redis_loader
```

The `redis_loader` service is actually a Python module.
The scripts in the `redis_loader` container's `/docker-entrypoint-initdb.d/` directory can run this python module directly.
For example, the `data/docker-entrypoint-initdb.d/example.sh` script used in the [Quick Start](#quick-start) runs the example from the [Command-line](#command-line) section:
```console
python -u -m redis_loader \
    gff \
        --genus Glycine \
        --species max \
        --strain Wm82 \
        --chromosome-gff https://github.com/legumeinfo/microservices/raw/main/tests/data/genome.gff3.gz \
        --gene-gff https://github.com/legumeinfo/microservices/raw/main/tests/data/genes.gff3.gz \
        --gfa https://github.com/legumeinfo/microservices/raw/main/tests/data/gfa.tsv.gz
```
The main advantage of this approach is that it can be used for automation and for loading batches of files.


For details about the `redis_loader` command-line options, use the `--help` flag:
```console
docker-compose -f compose.yml -f compose.prod.yml run redis_loader --help
```
More thorough documentation is available in the `redis_loader` [microservice documentation](https://github.com/legumeinfo/microservices/tree/main/redis_loader).
This includes instructions on how to use the `redis_loader` to load data from a [Chado](http://gmod.org/wiki/Chado_-_Getting_Started) database.


## Several Instances on One Host
One checkout can run any number of instances, each a Compose project with its own database, behind one shared reverse proxy.
Use `gcvctl` from the checkout:

```console
./gcvctl proxy            # start the shared proxy, and the webhook listener if configured
./gcvctl up glycine       # start one backend
./gcvctl up all           # start every backend in the inventory
./gcvctl ls               # list source IDs
./gcvctl down glycine     # or ./gcvctl down all
```

The default inventory is `instances.yaml`. Set `GCV_INSTANCES_FILE` to select a different
file. All managed backend projects share the host settings in `.env` and run the
`services` profile. The instance ID determines the proxy routes without further edits.

When migrating, inspect the old Redis container's `/data` mount and stop its project.
Move its contents, including any `dump.rdb.url` and `dump.rdb.sha256` markers, into `data/<new-id>/` before
starting the new project. Check the destination for existing files first. For a
loader-backed instance put its verified scripts in `data/<new-id>/docker-entrypoint-initdb.d/`.
Keep the original configs and snapshots until the new public routes pass verification.
Existing links that use a renamed ID need the new ID in their gene path and source parameters.

The reverse proxies expect [rootless Docker](https://docs.docker.com/engine/security/rootless/)'s socket, `$XDG_RUNTIME_DIR/docker.sock`; with rootful Docker, point them at its socket instead:
```console
export DOCKER_SOCKET=/var/run/docker.sock
```
Rootless Docker binds the shared proxy's default port, 80, only if unprivileged ports start at 80 or below (`sysctl net.ipv4.ip_unprivileged_port_start`); otherwise set `PROXY_PORT` to a higher one.

An inventory entry's optional `redis` mapping controls how the database is provisioned:

- **Local snapshot.** Set `requireExisting: true` and place a nonempty `dump.rdb` directly in `data/<id>/`. A missing snapshot stops startup. In this mode the loader mounts a guard that refuses to populate an empty database from scripts.
- **Downloaded snapshot.** Set `url`, and `sha256` to pin the database. The downloader records the upstream URL in `dump.rdb.url` and the database's digest in `dump.rdb.sha256`, and uses `dump.rdb.part` during transfer and `dump.rdb.next` (with its own `.url` and `.sha256`) during a switch. Keep these filenames reserved. The upstream filename can differ from the instance ID. Updating `url` or `sha256` and running `./gcvctl up <id>` refreshes the database, [without downtime](#switching-databases-without-downtime) if the instance is running. Downloads never replace a manually supplied snapshot.
- **Downloaded release asset.** For a GitHub release asset URL without `sha256`, such as `https://github.com/<owner>/<repo>/releases/download/<tag>/<file>.rdb`, `./gcvctl up <id>` reads the digest GitHub records for the asset and fetches the database again whenever it differs from `dump.rdb.sha256`. A release whose tag is replaced by each build is followed this way. If GitHub can't be reached, the database fetched before is kept. Set `GITHUB_TOKEN` in the environment to raise the API's limit of 60 unauthenticated requests an hour.
- **Loaded database.** Omit `url` and `requireExisting`. Put load scripts in `data/<id>/docker-entrypoint-initdb.d/` and run `./gcvctl load <id>`, as described in [Loading Data](#loading-data).

Set `redis.startPeriod` to override the shared Redis healthcheck startup period for a larger dataset.

### Switching databases without downtime

Each instance's microservices reach Redis through `redis-proxy`, an HAProxy in front of the `redis` service (`redis/haproxy.cfg`) that sends connections only to a Redis that has loaded its database. When `./gcvctl up <id>` finds that a running instance's downloaded database has changed, it switches it while the old one keeps serving:

1. It downloads the new database to `data/<id>/dump.rdb.next`.
2. It starts `redis-next` on that file and waits until it has loaded a GCV database, one holding `GCV_COMPATIBLE_SCHEMA_VERSIONS`.
3. It takes `redis` out of service in `redis-proxy`, so new connections go to `redis-next`, then moves the new database to `dump.rdb` and restarts `redis` on it.
4. Once `redis` has loaded it, `redis-proxy` sends new connections back to `redis`, and `gcvctl` removes `redis-next`.

Afterwards there is again one Redis and one `dump.rdb`. Between steps 2 and 4 the instance holds both databases in memory, so the host needs room for a second copy of the largest one it switches: a 700 MB file takes about 2.8 GB of memory once loaded. Connections open at either change of Redis are closed, and the microservices reconnect on their next request, so only a request in flight at that moment can fail.

If the new database can't be downloaded or loaded, `gcvctl` removes `redis-next` and the download, and `redis` keeps serving the old one. If `redis` doesn't come back on the new one, `redis-next` keeps serving until a later `./gcvctl up <id>` finishes the switch. `./gcvctl up all` carries on with the other instances after a failed one, and exits with an error naming it.

An instance that isn't running, or that doesn't run `redis-proxy` yet, starts or restarts the ordinary way, as does any instance under `./gcvctl compose <id> up`. `redis-next` is in the `swap` profile, so Compose never starts it on its own; `./gcvctl down <id>` removes it with the rest.

### Following rebuilt releases

The shared proxy can run a webhook listener ([adnanh/webhook](https://github.com/adnanh/webhook), defined in `proxy/webhook.yml`) that runs `./gcvctl up all` when GitHub reports that datastore-metadata's `build-gcv` workflow succeeded. `gcvctl` then fetches each release-backed database whose digest changed and [switches](#switching-databases-without-downtime) only those instances to it. `up all` also starts any instance in the inventory that was stopped, so take a source out of `instances.yaml` rather than only stopping it. The listener runs only where its secret is in place:

```console
mkdir -p secrets
openssl rand -hex 32 > secrets/github_webhook_secret
chmod 600 secrets/github_webhook_secret
./gcvctl proxy
```

In the GitHub repository that runs the workflow, add a webhook under Settings → Webhooks: payload URL `https://<DOMAIN>/hooks/gcv-databases`, content type `application/json`, the same secret, and only the **Workflow runs** event. The listener ignores requests without that secret's signature, other events and workflows, and runs that didn't succeed; nothing from a request reaches the command. Overlapping triggers run one after another. `docker logs gcv-proxy-webhook-1` shows each request and `gcvctl`'s output.

To stop the listener, delete the secret and run `./gcvctl proxy` again.

The listener has the host's Docker socket, and so control of the host's Docker. It mounts the checkout at its own path, because Docker resolves the bind mounts of the instances it starts on the host.

## Environment Variables
The services defined in the Compose files can be configured via the following environment variables.
We recommend setting these variables via the `.env` file [described below](#env).

### `DOMAIN` (required)
This sets the domain GCV and the microservices are served at.
Use `localhost` for testing on your own computer.

### `GCV_PORT` (default: `4200`)
This sets the port the GCV web app is served at.

### `GCV_PATH` (default: `/gcv/`)
This sets the path the GCV web app is served at. Note: a trailing slash is required!

### `TRAEFIK_PORT` (default: `80`)
This is the port the microservices are served at.

### `MICROSERVICES_PATH` (default: `/gcv/microservices`)
This is the path the microservices are served at. Note: there should be no trailing slash!

### `COMPOSE_PROJECT_NAME` (required in `compose.prod.yml`)
This sets the [project name](https://docs.docker.com/compose/#multiple-isolated-environments-on-a-single-host) in Compose.
We also use it to limit what services the Traefik reverse proxy controls, i.e. a Traefik reverse proxy only controls services that have the same Compose project name.
Note: setting the project name via the Compose `--project` command-line flag does not have the same effect; the `COMPOSE_PROJECT_NAME` environment variable must be given a value before using Compose, such as via the `.env` file.

### `TRAEFIK_LOG_LEVEL` (default: `ERROR` in `compose.prod.yml`, `DEBUG` in `compose.dev.yml`)
This sets the Traefik reverse proxy's log level.
Valid values are `DEBUG`, `PANIC`, `FATAL`, `ERROR`, `WARN`, and `INFO`.
See the [Traefik documentation](https://doc.traefik.io/traefik/observability/logs/#level) for details.

### `TRAEFIK_API_PORT` (default: `8080` in `compose.dev.yml`)
This sets what port the Traefik API is served at.
The Traefik API is disabled in the production `compose.prod.yml` file for security purposes.
See the [Traefik documentation](https://doc.traefik.io/traefik/operations/api/) for details.

### `REDIS_START_PERIOD` (default: `90s`)
This sets how long Docker Compose will wait for Redis to start before the service's [healthcheck](https://docs.docker.com/compose/compose-file/#healthcheck) is allowed to fail, for `redis`, `redis-next` and `redis-proxy` alike.
This value will need to be increased when loading a relatively large Redis `.rdb` database file.
See the [Docker Compose documentation](https://docs.docker.com/compose/compose-file/#specifying-durations) for valid values.


### `REDIS_DATA_DIR` (default: `./data/redis`; `./data/<id>` with a federated inventory)
The host directory holding the Redis database file.

### `INITDB_DIR` (default: `./data/docker-entrypoint-initdb.d`; `./data/<name>/docker-entrypoint-initdb.d` with `gcvctl`)
The host directory of scripts the `redis_loader` service runs when the database is empty.

### `RDB_REQUIRE_EXISTING` (default: `false`)

Set to `true` for an instance provisioned from a local snapshot. With `RDB_URL` unset, Redis starts only if its data directory contains a nonempty `dump.rdb` file.

### `RDB_URL` and `RDB_SHA256` (default: unset)
A prebuilt database to download into `REDIS_DATA_DIR` before Redis starts, and its SHA-256 digest.
The download is skipped when the database in place came from the same URL and matches the digest, and a download that doesn't match is refused, leaving the database in place.
With an inventory, `gcvctl` sets `RDB_SHA256` from GitHub for a release asset given without one.

### `GCV_IMAGE` (default: the release `compose.prod.yml` pins)
The GCV web app's image, such as one built from a branch to try a feature on one instance: `docker build -t gcv:my-feature gcv` in the `gcv` submodule checked out to it, then `GCV_IMAGE=gcv:my-feature`.
An image built on the host is used as it is; one in a registry is pulled if it's missing.

### `GCV_CONFIG` (default: `./config/config.json`)
The GCV web app's `config.json`, mounted over the one in its image, whose `config/img/` it refers to; give each instance with the web app its own, listing its servers.

### `PROXY_PORT` (default: `80`) and `GCV_NETWORK` (default: `gcv`)
The host port of the shared proxy in `proxy/`, and the Docker network joining it to each instance's reverse proxy.

### `DOCKER_SOCKET` (default: `$XDG_RUNTIME_DIR/docker.sock`)
The host's Docker socket, which each Traefik reverse proxy reads to discover the services it routes. The default is rootless Docker's; rootful Docker's is `/var/run/docker.sock`.

## Other Files and Directories

### `config/`
This directory contains the `config.json` file used to configure the GCV web app and other related assets. See the [GCV Wiki](https://github.com/legumeinfo/gcv/wiki/Client-Configuration) for details.

### `data/`
This directory is where data related to the microservices is stored.
Federated deployments keep each snapshot at `data/<id>/dump.rdb`. In a standalone deployment, the `redis/` subdirectory is where the Redis `.rdb` database file generated when you load data is stored, allowing data to persist between container restarts.
And the `docker-entrypoint-initdb.d/` subdirectory is where custom scripts for loading data should be placed; see the [Loading Data](#loading-data) section for details.

### `envoy/`
This directory contains files related to the configuration of the Envoy service used to resolve gRPC Web requests.

### `.env`
This file contains values for environment variables and will be automatically read by Compose before parsing the Compose files.
You can set the value of any of the environment variables discussed above in this file or tell Compose to load environment variables from a different file using the `--env-file` command-line flag.
Use the YAML inventory above to manage multiple federated backends.
