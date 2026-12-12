# Park Town Flask Sync Server

## Install

```powershell
cd src
python -m pip install -r requirements.txt
python run.py
```

The app serves the Agent Home at `http://127.0.0.1:5000/team` and Data Sheets at `http://127.0.0.1:5000/team/sheets`.

## Database

By default, the server uses SQLite at `parktown.db`. Set `DATABASE_URL` to a Supabase/Postgres connection string for production.

Example Supabase:

```env
DATABASE_URL=postgresql+psycopg://postgres:<password>@db.oajzhzlienxssplntktt.supabase.co:5432/postgres
SYNC_INTERVAL_SECONDS=45
SECRET_KEY=<random-secret>
```

Apply the SQL migration with `npx supabase db push` after linking project `oajzhzlienxssplntktt`, or execute `migrations/001_initial_schema.sql` in the Supabase SQL editor.

## API

- `GET /api/sheets?project_phase=ParkTown_phase_1`
- `POST /api/sheets`
- `PUT /api/sheets/<id>`
- `DELETE /api/sheets/<id>`
- `POST /api/sheets/<id>/sync`
- `POST /api/sync?project_phase=ParkTown_phase_1`
- `GET /api/inventory?project_phase=ParkTown_phase_1`
