# GCV Docker Compose
This repository contains files for running the [Genome Context Viewer (GCV)](https://github.com/legumeinfo/gcv) and the [microservices it depends on](https://github.com/legumeinfo/microservices) with Docker Compose.

For the federated portal, clone this repository with its GCV and microservices submodules. For a single-instance deployment using prebuilt images, use an archive from the [Releases page](https://github.com/legumeinfo/gcv-docker-compose/releases).

To clone with submodules:
```console
git clone --recurse-submodules https://github.com/legumeinfo/gcv-docker-compose.git
```


## Quick start with one federated GCV

One portal at `/` searches the configured datasets. Each backend is a separate Compose project with its own Redis data directory and API prefix. The dataset ID comes from the instance filename and is part of shareable gene URLs. Keep it stable when changing a display name or API address.

From a checkout with the submodules initialized, create an env file for each dataset you actually serve. For example:

```sh
git submodule update --init gcv microservices
cp instances/lis.env.sample instances/lis.env
cp instances/glycine.env.sample instances/glycine.env
cp instances/arachis.env.sample instances/arachis.env
```

Set `DOMAIN` in the top-level `.env` and the instance files to the public hostname (default `localhost`). Set `MICROSERVICES_PATH=/api/<instance>` in each instance file (for example, `/api/lis`). The shared proxy returns HTTP 404 for unmatched API requests. Point `REDIS_DATA_DIR` at its existing database directory, supply an `RDB_URL`, or load it as described below. For production, terminate HTTPS at your edge and forward the public Host and paths to the shared proxy.

```sh
./gcvctl portal config   # validate the registry and generate the frontend config
./gcvctl up              # shared proxy, configured instances and root frontend
```

Open the root of the public hostname (locally, `http://localhost/`). This workflow uses Python 3 and Docker Compose and builds the portal from the pinned GCV submodule. Set `GCV_FRONTEND_DIR` to an absolute path to build a different checkout. Source configuration is generated in `federation/generated/config.json`; nginx reads updates on the next browser reload. Run `./gcvctl portal config` after adding, removing or renaming a dataset. Use `./gcvctl portal down` to stop only the frontend.

**Existing hosted backends.** To pilot against running stacks, set `GCV_PUBLIC_API` in each instance env to the browser-visible API prefix. Use the prefix from its deployed configuration, which can differ from its GCV page path. Use same-origin paths routed by your edge or absolute HTTPS URLs with CORS support for both HTTP and gRPC-Web. Run `./gcvctl portal` to start just the proxy and frontend.

**Overlapping coverage.** GCV searches gene identifiers and genomic regions across the selected sources. If a gene matches in two databases, the results table displays one row per source. Use the Source column to choose the intended record. Each gene link includes its source ID.

The [dataset registry](federation/datasets.json) maps the 17 production datasets to their gene family bases. Create `instances/<dataset>.env` with `COMPOSE_PROFILES=services`, `DOMAIN`, and a unique `MICROSERVICES_PATH` for each database you serve. When an instance uses a different name, such as `local-lis`, set `GCV_DATASET=lis`. The filename remains its public source ID. An unregistered instance compares only within itself by default. Set `GCV_FAMILY_BASE` to declare its family namespace. Each source can also override the template's gene, region, and family tree links with `GCV_GENE_LINKS`, `GCV_REGION_LINKS`, and `GCV_FAMILY_TREE_LINK`. An empty override disables that link.

Search covers every enabled dataset by default. Opening a result compares it with sources that share its family base. Selecting references from several bases produces separate groups in the viewer. Family names and gene names can repeat across databases. Source IDs in a gene URL preserve which records were selected. The viewer URL only needs analysis settings that differ from its defaults, or explicit source restrictions.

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
The `gcvctl` script runs them:
```console
./gcvctl proxy            # start the shared proxy, once
./gcvctl up glycine       # start the instance configured by instances/glycine.env
./gcvctl up all           # start every instance in instances/
./gcvctl ls               # list the configured instances
./gcvctl down glycine     # or ./gcvctl down all
```

Each instance is configured by `instances/<name>.env`; copy `instances/example.env.sample` to start one.
Its `MICROSERVICES_PATH` must be unique: the shared proxy routes everything under it to that instance's own reverse proxy, which it finds by the labels `compose.shared.yml` gives it.
With `COMPOSE_PROFILES=all`, the instance's GCV web app is routed everything under its `GCV_PATH`, which must be unique too, and reads its `GCV_CONFIG`.
Starting an instance is therefore all it takes to route it; no proxy configuration needs editing.
An instance's database is stored in `data/<name>/redis/`.

The reverse proxies expect [rootless Docker](https://docs.docker.com/engine/security/rootless/)'s socket, `$XDG_RUNTIME_DIR/docker.sock`; with rootful Docker, point them at its socket instead:
```console
export DOCKER_SOCKET=/var/run/docker.sock
```
Rootless Docker binds the shared proxy's default port, 80, only if unprivileged ports start at 80 or below (`sysctl net.ipv4.ip_unprivileged_port_start`); otherwise set `PROXY_PORT` to a higher one.

An instance gets its database in one of three ways:
- **Prebuilt:** set `RDB_URL` (and preferably `RDB_SHA256`) and the database is downloaded before Redis starts. Change `RDB_URL` and run `./gcvctl up <name>` again to replace it; Redis restarts to read it.
- **Loaded:** put load scripts in `data/<name>/docker-entrypoint-initdb.d/` and run `./gcvctl load <name>`, as described in [Loading Data](#loading-data).
- **Local:** leave `RDB_URL` unset and put a database at `data/<name>/redis/dump.rdb`, or set `REDIS_DATA_DIR` to the directory holding one, such as an older deployment's `data/redis`. Redis only reads it, since it never saves.

A database that wasn't fetched from `RDB_URL` is never replaced by one that is: with `RDB_URL` set, `./gcvctl up` refuses until the database is moved away.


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
This sets how long Docker Compose will wait for Redis to start before the service's [healthcheck](https://docs.docker.com/compose/compose-file/#healthcheck) is allowed to fail.
This value will need to be increased when loading a relatively large Redis `.rdb` database file.
See the [Docker Compose documentation](https://docs.docker.com/compose/compose-file/#specifying-durations) for valid values.


### `REDIS_DATA_DIR` (default: `./data/redis`; `./data/<name>/redis` with `gcvctl`)
The host directory holding the Redis database file.

### `INITDB_DIR` (default: `./data/docker-entrypoint-initdb.d`; `./data/<name>/docker-entrypoint-initdb.d` with `gcvctl`)
The host directory of scripts the `redis_loader` service runs when the database is empty.

### `RDB_URL` and `RDB_SHA256` (default: unset)
A prebuilt database to download into `REDIS_DATA_DIR` before Redis starts, and its SHA-256 digest.
The download is skipped when the database in place came from the same URL and matches the digest, and a download that doesn't match is refused, leaving the database in place.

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
The `redis/` subdirectory is where the Redis `.rdb` database file generated when you load data is stored, allowing data to persist between container restarts.
And the `docker-entrypoint-initdb.d/` subdirectory is where custom scripts for loading data should be placed; see the [Loading Data](#loading-data) section for details.

### `envoy/`
This directory contains files related to the configuration of the Envoy service used to resolve gRPC Web requests.

### `.env`
This file contains values for environment variables and will be automatically read by Compose before parsing the Compose files.
You can set the value of any of the environment variables discussed above in this file or tell Compose to load environment variables from a different file using the `--env-file` command-line flag.
If you plan to deploy multiple instances of the microservices, we recommend using this flag with a different `.env` file for each instance, e.g. `.a.env` and `.b.env`. See the [Compose documentation](https://docs.docker.com/compose/env-file/) for details.
