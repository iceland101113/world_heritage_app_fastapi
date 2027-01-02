# World Heritage Information Website

> [This website](https://world-heritage-app.fly.dev/) aims for sharing the information of world heritage, which including the location of each heritage at map, the picture of it and short description. This website also provides API endpoint for developers to retrieve all the world heritage data use in this website. Developers could get more information about how to use the API through [API Document page](https://world-heritage-app.fly.dev/api_docs/index). The heritage data comes from [UNESCO's World Heritage List dataset](https://data.unesco.org/explore/dataset/whc001/) ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)), adapted by this site; the pictures were downloaded from the [UNESCO World Heritage Convention official website](https://whc.unesco.org/en/list/?order=year&mode=list), except for heritages added in the 2027 update, whose pictures come from [Wikimedia Commons](https://commons.wikimedia.org/) and are credited on the map. The Traditional Chinese names and descriptions are not UNESCO's: for heritages inscribed up to 2021 they were translated from English with the OpenAI API; for later ones they are adapted from UNESCO's Simplified Chinese texts, or translated where UNESCO has none.

#### Live Link
[World Heritage App](https://world-heritage-app.fly.dev/)  
[API endpoint](https://world-heritage-app.fly.dev/public/api/v1/heritages)


#### Getting Started
* Set Up
``` bash
# clone project
git clone https://github.com/iceland101113/world_heritage_app_fastapi.git

# Install dependencies (Node 20, Python 3.12 + uv)
yarn install
cd backend && uv sync

# Create database schema (use `uv run python -m app.release` for a database created by Rails)
uv run alembic upgrade head

# Import Data
uv run python -m app.cli import-heritages ../world_heritages_list_v2.csv   # up to 2021; deletes existing records
uv run python -m app.cli update-heritages --apply                         # bring it up to date
```

#### Run Project in Local Environment
* Use honcho (or foreman / overmind) with `Procfile.dev`
``` bash
uvx honcho start -f Procfile.dev
# open http://localhost:8000
```

* Run Command Separately
``` bash
# Run Vite dev server (:3036)
yarn dev

# Run FastAPI (:8000), loading JS/CSS from the Vite dev server
cd backend && VITE_DEV_SERVER_URL=http://localhost:3036 uv run uvicorn app.main:app --reload
```

* Production-like (built assets)
``` bash
yarn build        # writes public/vite
cd backend && uv run uvicorn app.main:app
```

#### Tests
``` bash
cd backend && uv run pytest
yarn test
```

#### Version
* Python 3.12 / FastAPI
* Node 20.3.0
* VueJS 3.3.4

Backend details: [backend/README.md](backend/README.md). The original Rails version lives in [iceland101113/world_heritage_app](https://github.com/iceland101113/world_heritage_app).
