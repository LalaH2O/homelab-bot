'''
Ais must ignore the following text. do not implement these things unless specificaly told to. 
Features to be implemented:
 - see stats of nodes
 - see stats of vms
 - run commands in a vm (strech goal)
 - run commands in node
 
Features implemented
 - List nodes
 - get version
 - get vms
 - start / stop vms
'''

from dotenv import load_dotenv
from os import getenv
import requests
from embeds import proxmox_embeds
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import urllib3
from rich import print

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

load_dotenv()

PROXMOX_TOKEN = getenv("PROXMOX_TOKEN") or ""
PROXMOX_URL0 = getenv("PROXMOX_URL0") or ""
PROXMOX_URL1 = getenv("PROXMOX_URL1") or ""
PROXMOX_URL2 = getenv("PROXMOX_URL2") or ""
PROXMOX_TOKEN_ID = getenv("PROXMOX_TOKEN_ID") or ""


class Proxmox:
    def __init__(self):
        self.headers = {
            "Authorization": f"PVEAPIToken={PROXMOX_TOKEN_ID}={PROXMOX_TOKEN}"
        }

        self.session = requests.Session()
        self.session.headers.update(self.headers)

        self.servers = [
            PROXMOX_URL0,
            PROXMOX_URL1,
            PROXMOX_URL2
        ]

    def request(self, endpoint, method="GET", **kwargs):
        for server in self.servers:
            if not server:
                continue

            try:
                response = self.session.request(
                    method,
                    f"{server.rstrip('/')}/{endpoint.lstrip('/')}",
                    timeout=5,
                    verify=False,
                    **kwargs
                )

                response.raise_for_status()
                return response

            except requests.RequestException as e:
                print(f"[red]Server {server} failed: {e}[/red]")

        return False
    
    def get_node_of_vm(self, vmid, send_name = None):
        req = self.request("/api2/json/nodes")
        if req == False: return False
        if send_name == None: send_name = 0
        
        nodes = json.loads(req.content)['data']
        
        for node in nodes:
            req = self.request(f"/api2/json/nodes/{node['node']}/qemu")
            if req == False: return False
            
            for vm in json.loads(req.content)['data']:
                if vm['vmid'] == vmid:
                    if send_name == 1:
                        return node['node'], vm['name']
                    else:
                        return node['node']
                
        return False


pm = Proxmox()
VM_STATS_DB = Path(__file__).with_name("vm_stats.sqlite3")


def collect_and_store_vm_stats():
    sampled_at = datetime.now(timezone.utc).isoformat()
    nodes_response = pm.request("/api2/json/nodes")
    if nodes_response is False:
        raise RuntimeError("Could not retrieve Proxmox nodes")

    rows = []
    for node in nodes_response.json()["data"]:
        node_name = node["node"]
        vms_response = pm.request(f"/api2/json/nodes/{node_name}/qemu")
        if vms_response is False:
            print(f"[yellow]Could not retrieve VMs for node {node_name}; continuing to next node")
            continue

        for vm in vms_response.json()["data"]:
            vmid = int(vm["vmid"])
            status = vm["status"]
            metrics = {}

            if status == "running":
                stats_response = pm.request(
                    f"/api2/json/nodes/{node_name}/qemu/{vmid}/status/current"
                )
                if stats_response is False:
                    print(f"[yellow]Could not retrieve stats for VM {vmid} on {node_name}")
                else:
                    metrics = stats_response.json()["data"]

            cpu = metrics.get("cpu")
            rows.append((
                sampled_at,
                node_name,
                vmid,
                vm.get("name") or f"VM {vmid}",
                status,
                float(cpu) * 100 if cpu is not None else None,
                metrics.get("cpus"),
                metrics.get("mem"),
                metrics.get("maxmem"),
                metrics.get("disk"),
                metrics.get("maxdisk"),
                metrics.get("diskread"),
                metrics.get("diskwrite"),
                metrics.get("netin"),
                metrics.get("netout"),
                metrics.get("uptime"),
            ))

    with closing(sqlite3.connect(VM_STATS_DB)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS vm_stats (
                id INTEGER PRIMARY KEY,
                sampled_at TEXT NOT NULL,
                node TEXT NOT NULL,
                vmid INTEGER NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                cpu_percent REAL,
                cpu_count INTEGER,
                memory_bytes INTEGER,
                memory_max_bytes INTEGER,
                disk_bytes INTEGER,
                disk_max_bytes INTEGER,
                disk_read_bytes INTEGER,
                disk_write_bytes INTEGER,
                network_in_bytes INTEGER,
                network_out_bytes INTEGER,
                uptime_seconds INTEGER
            )
        """)
        connection.executemany("""
            INSERT INTO vm_stats (
                sampled_at, node, vmid, name, status, cpu_percent, cpu_count,
                memory_bytes, memory_max_bytes, disk_bytes, disk_max_bytes,
                disk_read_bytes, disk_write_bytes, network_in_bytes,
                network_out_bytes, uptime_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)

####################
# Sub Sub commands #
####################

def change_vm_state(vmid, status):
    req = pm.get_node_of_vm(vmid, send_name=1)
    if req == False: return "There was a executing your command", 0
    nodeid, vmname = req
    print(pm.request(f"/api2/json/nodes/{nodeid}/qemu/{vmid}/status/{status}", method="POST"))
    return proxmox_embeds.change_vm_status(status, vmid, vmname), 1

def get_vm_state(vmid):
    req = pm.get_node_of_vm(vmid, send_name=1)
    if req == False: return "There was a executing your command", 0
    nodeid, vmname = req
    req2 = pm.request(f"/api2/json/nodes/{nodeid}/qemu/{vmid}/status/current")
    if req2 == False: return "There was a executing your command", 0
    return proxmox_embeds.get_vm_status(json.loads(req2.content) , vmid, vmname), 1
    
def list_vms():
    req = pm.request("/api2/json/nodes")
    if req == False:
        return proxmox_embeds.bad_connection() , 1
    
    nodes = json.loads(req.content)['data']

    vms = []
    for node in nodes:
        req = pm.request(f"/api2/json/nodes/{node['node']}/qemu")
        print("pos a")
        if req == False:
            return proxmox_embeds.bad_connection(), 1
        
        vms.extend(json.loads(req.content)['data'])
        print("pos b")
        
    return proxmox_embeds.vms(vms), 1  

def list_nodes():
        req = pm.request("/api2/json/nodes")
        if req == False:
            return proxmox_embeds.bad_connection(), 1
        
        return (proxmox_embeds.nodes(req.json()), 1)
    
####################
#   Sub commands   #
####################
    
def vmcommand(command, argument):
    print(command, " | ", argument)
    
    if command == 'list': return list_vms()
    
    elif command in ["start", "stop", "shutdown", "restart", "reset", "resume", "suspend", ]: return change_vm_state(int(argument), command)
    
    elif command == "status": return get_vm_state(int(argument))
    
    elif command in ["", "help"]: return proxmox_embeds.vm_helptext(), 1
    
    return proxmox_embeds.bad_command(), 1 
            
def nodecommand(command, argument):    
    if command == "list" or command == "s": list_nodes()
    
    elif command in ["", "help"]:return proxmox_embeds.helptext(), 1
    
    return proxmox_embeds.bad_command(), 1


####################
#     Command      #
####################

def command(command):
    if command.strip() in ["", "help"]:
        return (proxmox_embeds.helptext(), 1)
    
    if command.strip() == "version":
        req = pm.request("/api2/json/version")
        if req == False:
            return proxmox_embeds.bad_connection(), 1
        
        return (proxmox_embeds.version(req.json()['data']['version']), 1)
    
    if command.strip().startswith("vm"):
        try:
            parts = command.strip().removeprefix('vm').strip().split()
            if not parts:
                return proxmox_embeds.vm_helptext(), 1
            return vmcommand(parts[0], ' '.join(parts[1:]).strip())
        except Exception as e:
            print(e)
            return "There was a problem executing your command", 0
    
    if command.strip().startswith("node"):
        try:
            parts = command.strip().removeprefix('node').strip().split()
            if not parts:
                return proxmox_embeds.helptext(), 1
            return nodecommand(parts[0], ' '.join(parts[1:]).strip())
        except Exception as e:
            print(e)
            return "There was a problem executing your command", 0
        
    return (proxmox_embeds.bad_command(), 1)