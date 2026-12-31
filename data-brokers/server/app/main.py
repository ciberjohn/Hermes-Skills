"""One process: the dashboard (tunnelled), the agent API (loopback only) and the send loop."""
import asyncio
import logging

import uvicorn

from . import agent_api, brokers, config, dashboard, db, service
from .access import Verifier


async def sender(cfg, store):
    while True:
        try:
            await asyncio.to_thread(service.send_approved, store, cfg)
        except Exception:
            logging.getLogger("databrokers").exception("send loop")
        await asyncio.sleep(20)


async def serve():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = config.load()
    store = db.DB(cfg.db_path)
    brokers.catalog()
    logging.getLogger("databrokers").info("dry_run=%s access_ready=%s smtp_ready=%s", cfg.dry_run, cfg.access_ready, cfg.smtp_ready)
    servers = [uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning", server_header=False))
               for app, port in ((dashboard.create(cfg, store, Verifier(cfg)), 8931), (agent_api.create(cfg, store), 8932))]
    await asyncio.gather(sender(cfg, store), *(s.serve() for s in servers))


if __name__ == "__main__":
    asyncio.run(serve())
