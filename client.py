from __future__ import annotations
import asyncio
import json
import os
import multiprocessing
import subprocess
from typing import Any, Dict
import zipfile
from asyncio import StreamReader, StreamWriter
import ModuleUpdate
import Utils
from settings import get_settings

ModuleUpdate.update()
import requests

# CommonClient import first to trigger ModuleUpdater
from CommonClient import CommonContext, server_loop, gui_enabled, \
    ClientCommandProcessor, logger, get_base_parser

class FoMCommandProcessor(ClientCommandProcessor):
    def __init__(self,ctx):
            super.__init__(ctx)

class FoMContext(CommonContext):
    tags = {"AP"}
    game = "Fields of Mistria"
    items_handling = 0b111

    client_loop: asyncio.Task[None]
    slot_data: Dict[str, Utils.Any] = {}
    deathlink = False
    goal = 0
    museum_completion_percentage = 100
    story_checks = False
    renown_level = False
    renown_rank = False
    elevatorsanity = False
    seed_name = int | None
    item_dict = {}
    loc_set = set()
    mod_path = ""

    def __init__(self, server_address, password):
        super(FoMContext, self).__init__(server_address, password)
        self.tags = {"AP"}
        self.game = "Fields of Mistria"
        self.slot_data: Dict[str, Any] = {}
        
        mod_data_path = get_settings().fom_settings.mod_data_path        
        
        if not os.path.exists(mod_data_path):
            mod_data_path = Utils.user_path(mod_data_path)
        
        self.mod_path = mod_data_path + "/ap_rando"

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super(FoMContext, self).server_auth(password_requested)
        await self.get_username()
        self.tags = set()
        await self.send_connect()

    async def connect(self, address: typing.Optional[str] = None):
        #resetFilesStates()
        await super().connect(address)
    
    async def disconnect(self, allow_autoreconnect: bool = False):
        self.resetFilesStates()
        await super().disconnect(allow_autoreconnect)

    async def connection_closed(self):
        self.resetFilesStates()
        await super().connection_closed()

    async def shutdown(self):
        self.resetFilesStates()
        await super().shutdown()


    def on_deathlink(self, data: Utils.Dict[str, Utils.Any]) -> None:
        source = data.get('source', 'Unknown')
        cause = data.get('cause', '') or f"{source} died"
    
        try:
            with open(self.mod_path + "/seeds/" + self.seed_name + "/deathlink.json", 'w') as f:
                f.write(f"{{\"received_msg\": \"{cause}\"}}")
        except:
            logger.info("Attempted to send to deathlink.json but could not.")
        super().on_deathlink(data)

    async def send_death(self, death_text: str = ""):
        """
        Send a death link notification to other players.
        """
        if "DeathLink" not in self.tags:
            return

        if self.server and self.server.socket:
            self.last_death_link = time.time()
            logger.info("DeathLink: Sending death to your friends...")
            await self.send_msgs([{
                "cmd": "Bounce",
                "tags": ["DeathLink"],
                "data": {
                    "time": self.last_death_link,
                    "source": self.auth,
                    "cause": death_text or f"{self.auth} died"
                }
            }])
        
            try:
                with open(self.mod_path + "/seeds/" + self.seed_name + "/deathlink.json", 'w') as f:
                    dl_file = {
                        "dl_cause": "None",
                        "received_msg": "None"
                    }
                    dl_json = json.dumps(dl_file, indent = 4)
                    f.write(dl_json)
            except Exception as e:
                print("Error writing deathlink.json")
                print(e)

    def run_gui(self):
        from kvui import GameManager

        class FoMManager(GameManager):
            logging_pairs = [
                ("Client", "Archipelago")
            ]
            base_title = "Archipelago Fields of Mistria Client"

        self.ui = FoMManager(self)
        self.ui_task = asyncio.create_task(self.ui.async_run(), name="UI")

    async def fomclient_loop(self) -> None:
        while not self.exit_event.is_set():
            if self.seed_name:
                try:
                    with open(self.mod_path + "/seeds/" + self.seed_name + "/locations.json", 'r') as f:
                        locs = json.load(f)
                        for loc in locs["locations"]:
                            self.loc_set.add(loc)
                        await self.check_locations(self.loc_set)
                    with open(self.mod_path + "/seeds/status.json") as g:
                        status = json.load(g)
                        try:
                            if status["goal"]:
                                await self.send_msgs([{"cmd": "StatusUpdate", "status": 30}])
                        except KeyError:
                            return
                    with open(self.mod_path + "/seeds/" + self.seed_name + "/deathlink.json", 'r') as h:
                        try:
                            dl_info = json.load(h)
                            if dl_info["dl_cause"] != "None":
                                self.send_death(dl_info["dl_cause"])
                        except Exception as e:
                            print(e)
                except Exception as e:
                    logger.exception(e)
            await asyncio.sleep(1)


    def on_package(self, cmd: str, args: Dict[str, Any]) -> None:

        if cmd == "RoomInfo":
            self.seed_name = args["seed_name"]
            
            with open(self.mod_path+"/seeds/status.json", 'w') as f:
                connection_data = {
                    "connected": True,
                    "seed_name": self.seed_name,
                    "goal": False
                }
                connect_json_str = json.dumps(connection_data, indent=4)
                f.write(connect_json_str)

            if not os.path.exists(self.mod_path+"/seeds"):
                os.makedirs(self.mod_path+ "/seeds")

            if not os.path.exists(self.mod_path + "/seeds/" +self.seed_name):
                os.mkdir(self.mod_path + "/seeds/" + self.seed_name)

            try:
                open(self.mod_path + "/seeds/" + self.seed_name + "/items.json", 'x')
            except:
                print("items.json already exists")

            try:
                with open(self.mod_path + "/seeds/" + self.seed_name + "/locations.json", 'x') as f:
                    f.write("{\"locations\": []}")
            except:
                print("locations.json already exists")
        
        if cmd == "Connected":
            self.deathlink = args["slot_data"]["death_link"] == 1

            self.goal = args["slot_data"]["goal"]
            match self.goal:
                case _:
                    self.museum_completion_percentage = args["slot_data"]["museum_completion_percentage"]
            self.story_checks = args["slot_data"]["story_checks"] == 1
            self.renown_level = args["slot_data"]["renown_level"] == 1
            self.renown_rank = args["slot_data"]["renown_rank"] == 1
            self.elevatorsanity = args["slot_data"]["elevatorsanity"] == 1
            players = {"0": "Server"}
            for player in args["players"]:
                players.update({str(player.slot): player.name})
            json_data = {
                "deathlink": self.deathlink,
                "goal": self.goal,
                "museum_completion_percentage": self.museum_completion_percentage,
                "story_checks": self.story_checks,
                "renown_level": self.renown_level,
                "renown_rank": self.renown_rank,
                "elevatorsanity": self.elevatorsanity,
                "players": players
            }
            
            if self.deathlink == 1:
                self.tags.add("DeathLink")
                logger.info("Deathlink enabled.")
                try:
                    with open(self.mod_path + "/seeds/" + self.seed_name + "/deathlink.json", 'w') as f:
                        dl_file = {
                            "dl_cause": "None",
                            "received_msg": "None"
                        }
                        dl_json = json.dumps(dl_file, indent = 4)
                        f.write(dl_json)
                except Exception as e:
                    print("Error writing deathlink.json")
                    print(e)
            else:
                self.tags.discard("DeathLink")
                logger.info("Deathlink disabled.")
                
            asyncio.create_task(self.send_msgs([{"cmd": "ConnectUpdate", "tags": list(self.tags)}]))

            json_str = json.dumps(json_data, indent = 4)

            with open(self.mod_path + "/seeds/"+ self.seed_name+"/settings.json", 'w') as f:
                f.write(json_str)
            

        if cmd == "ReceivedItems":
            for Item in args["items"]:
                if Item.item in self.item_dict:
                    self.item_dict[Item.item]["amt"] += 1
                    self.item_dict[Item.item]["latest_sender"] = Item.player
                else:
                    self.item_dict.update({Item.item: {"amt": 1, "latest_sender": Item.player}})

            item_json = json.dumps(self.item_dict)

            try:
                with open(self.mod_path + "/seeds/" + self.seed_name + "/items.json", 'w') as f:
                    f.write(item_json)
            except:
                with open(self.mod_path + "/seeds/" + self.seed_name + "/items.json", 'w') as f:
                    f.write(item_json)


    def resetFilesStates(self) -> None:
        if self.seed_name is None:
            return
        mod_path = get_settings().fom_settings.mod_data_path + "/ap_rando"
        
        try:
            os.remove(self.mod_path + "/seeds/" + self.seed_name + "/settings.json")
        except FileNotFoundError:
            return
        try:
            os.remove(self.mod_path + "/seeds/" + self.seed_name + "/items.json")
        except FileNotFoundError:
            return
        try:
            os.remove(self.mod_path + "/seeds/" + self.seed_name + "/deathlink.json")
        except FileNotFoundError:
            return
        
        with open(self.mod_path+"/seeds/status.json", 'w') as f:
            connection_data = {
                "connected": False
            }
            connect_json_str = json.dumps(connection_data, indent=4)
            f.write(connect_json_str)

            

def launch(*args):
    async def main(args):
        ctx = FoMContext(args.connect, args.password)
        ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
        ctx.client_loop = asyncio.create_task(ctx.fomclient_loop(), name="client loop")

        if gui_enabled:
            ctx.run_gui()
        ctx.run_cli()


        await ctx.exit_event.wait()
        ctx.server_address = None

        await ctx.exit_event.wait()
        await ctx.shutdown()

    import colorama

    parser = get_base_parser(description="FoM Client")

    args, rest = parser.parse_known_args()
    colorama.init()
    asyncio.run(main(args))
    colorama.deinit()
