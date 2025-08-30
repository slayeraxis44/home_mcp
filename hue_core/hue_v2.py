# hue_core/hue_v2.py
import json, ssl, http.client
from typing import Any, Dict, List, Optional, Tuple
# --- add these 4 lines near the top ---
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
# --- end additions ---

class HueV2Client:
    """
    Minimal Philips Hue v2 client using /clip/v2/resource endpoints.
    Uses HTTPS on port 443 with 'hue-application-key' header.
    """
    def __init__(self, bridge_ip: str, app_key: str, verify_tls: bool = False, timeout: int = 6):
        self.bridge_ip = bridge_ip
        self.app_key = app_key
        self.timeout = timeout
        self._ctx = ssl.create_default_context() if verify_tls else ssl._create_unverified_context()

    # ---------- low-level ----------
    def _https(self) -> http.client.HTTPSConnection:
        return http.client.HTTPSConnection(self.bridge_ip, 443, context=self._ctx, timeout=self.timeout)

    def _headers(self) -> Dict[str, str]:
        return {
            "hue-application-key": self.app_key,
            "Content-Type": "application/json",
        }

    def _get(self, path: str) -> Dict[str, Any]:
        conn = self._https()
        conn.request("GET", path, headers=self._headers())
        res = conn.getresponse()
        data = res.read().decode("utf-8")
        conn.close()
        return json.loads(data)

    def _put(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(payload)
        conn = self._https()
        conn.request("PUT", path, body=body, headers=self._headers())
        res = conn.getresponse()
        data = res.read().decode("utf-8")
        conn.close()
        return json.loads(data)

    # ---------- v2 resources ----------
    def rooms(self) -> List[Dict[str, Any]]:
        out = self._get("/clip/v2/resource/room")
        return out.get("data", [])

    def lights(self) -> List[Dict[str, Any]]:
        out = self._get("/clip/v2/resource/light")
        return out.get("data", [])

    def devices(self) -> List[Dict[str, Any]]:
        out = self._get("/clip/v2/resource/device")
        return out.get("data", [])

    def grouped_lights(self) -> List[Dict[str, Any]]:
        out = self._get("/clip/v2/resource/grouped_light")
        return out.get("data", [])

    # ---------- helpers & mapping ----------
    @staticmethod
    def rid(item: Dict[str, Any]) -> str:
        # v2 resources have "id" (UUID-ish) and "id_v1"; MCP-facing we'll use "id"
        return item.get("id")

    @staticmethod
    def rtype(item: Dict[str, Any]) -> str:
        return item.get("type")

    @staticmethod
    def name(item: Dict[str, Any]) -> str:
        meta = item.get("metadata") or {}
        return meta.get("name") or item.get("id")

    @staticmethod
    def owner_rid(item: Dict[str, Any]) -> Optional[str]:
        # lights have "owner": {"rid":..., "rtype":"device"}
        own = item.get("owner")
        if isinstance(own, dict):
            return own.get("rid")
        return None

    @staticmethod
    def children_rids(room: Dict[str, Any]) -> List[str]:
        # rooms have "children":[{"rid":..., "rtype":"device"}, ...]
        kids = []
        for ch in room.get("children", []):
            rid = ch.get("rid")
            if rid:
                kids.append(rid)
        return kids

    def map_rooms_to_lights(self) -> Dict[str, List[Dict[str, Any]]]:
        """
        Returns: { room_rid: [light_resource, ...], ... }
        Uses: room.children (devices) -> light.owner == device rid
        """
        rooms = self.rooms()
        lights = self.lights()
        by_device: Dict[str, List[Dict[str, Any]]] = {}
        for lt in lights:
            d_rid = self.owner_rid(lt)
            if d_rid:
                by_device.setdefault(d_rid, []).append(lt)

        result: Dict[str, List[Dict[str, Any]]] = {}
        for rm in rooms:
            r_rid = self.rid(rm)
            device_rids = self.children_rids(rm)
            collected: List[Dict[str, Any]] = []
            for d_rid in device_rids:
                collected.extend(by_device.get(d_rid, []))
            result[r_rid] = collected
        return result

    def grouped_light_for_room(self, room_rid: str) -> Optional[Dict[str, Any]]:
        """
        Find the grouped_light owned by this room for aggregate control.
        """
        for gl in self.grouped_lights():
            owner = gl.get("owner") or {}
            if owner.get("rid") == room_rid and owner.get("rtype") == "room":
                return gl
        return None

    # ---------- resolution ----------
    def find_room(self, identifier: str) -> Optional[Dict[str, Any]]:
        """
        Find a room by case-insensitive name or by exact id (rid).
        """
        identifier = identifier.strip()
        rms = self.rooms()
        for rm in rms:
            if identifier == self.rid(rm):
                return rm
        il = identifier.lower()
        for rm in rms:
            if self.name(rm).lower() == il:
                return rm
        return None

    def find_light(self, identifier: str) -> Optional[Dict[str, Any]]:
        """
        Find a light by case-insensitive name or by exact id (rid).
        """
        identifier = identifier.strip()
        lts = self.lights()
        for lt in lts:
            if identifier == self.rid(lt):
                return lt
        il = identifier.lower()
        for lt in lts:
            if self.name(lt).lower() == il:
                return lt
        return None

    # ---------- capability checks ----------
    @staticmethod
    def is_color_capable(light: Dict[str, Any]) -> bool:
        # color-capable lights include "color" object in v2
        return "color" in light

    @staticmethod
    def supports_ct(light: Dict[str, Any]) -> bool:
        return "color_temperature" in light

    # ---------- state readers ----------
    @staticmethod
    def light_state_view(light: Dict[str, Any]) -> Dict[str, Any]:
        on = (light.get("on") or {}).get("on")
        bri = (light.get("dimming") or {}).get("brightness")
        color_xy = None
        mirek = None
        if "color" in light:
            xy = (light["color"].get("xy") or {})
            if "x" in xy and "y" in xy:
                color_xy = {"x": xy["x"], "y": xy["y"]}
        if "color_temperature" in light:
            mirek = light["color_temperature"].get("mirek")
        return {
            "id": light.get("id"),
            "name": (light.get("metadata") or {}).get("name"),
            "on": on,
            "brightness": bri,    # 0..100 float
            "color_capable": "color" in light,
            "supports_ct": "color_temperature" in light,
            "xy": color_xy,
            "mirek": mirek,
        }

    def grouped_light_state_view(self, gl: Dict[str, Any]) -> Dict[str, Any]:
        on = (gl.get("on") or {}).get("on")
        bri = (gl.get("dimming") or {}).get("brightness")
        color_xy = None
        mirek = None
        if "color" in gl:
            xy = (gl["color"].get("xy") or {})
            if "x" in xy and "y" in xy:
                color_xy = {"x": xy["x"], "y": xy["y"]}
        if "color_temperature" in gl:
            mirek = gl["color_temperature"].get("mirek")
        return {
            "id": gl.get("id"),
            "on": on,
            "brightness": bri,
            "xy": color_xy,
            "mirek": mirek,
        }

    # ---------- setters ----------
    @staticmethod
    def kelvin_to_mirek(kelvin: int) -> int:
        kelvin = max(1000, min(6500, int(kelvin)))
        return int(1_000_000 / kelvin)

    @staticmethod
    def pct_to_brightness(pct: float) -> float:
        pct = float(pct)
        return max(0.0, min(100.0, pct))

    def set_grouped_light(
        self,
        grouped_light_id: str,
        on: Optional[bool] = None,
        brightness_pct: Optional[float] = None,
        xy: Optional[Tuple[float, float]] = None,
        kelvin: Optional[int] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {}
        if on is not None:
            body["on"] = {"on": bool(on)}
        if brightness_pct is not None:
            body["dimming"] = {"brightness": self.pct_to_brightness(brightness_pct)}
            # turning brightness also implies "on" for user expectations
            body.setdefault("on", {"on": True})
        if xy is not None:
            x, y = float(xy[0]), float(xy[1])
            body["color"] = {"xy": {"x": x, "y": y}}
            body.setdefault("on", {"on": True})
        if kelvin is not None:
            mirek = self.kelvin_to_mirek(kelvin)
            body["color_temperature"] = {"mirek": mirek}
            body.setdefault("on", {"on": True})

        return self._put(f"/clip/v2/resource/grouped_light/{grouped_light_id}", body)

    def set_light(
        self,
        light_id: str,
        on: Optional[bool] = None,
        brightness_pct: Optional[float] = None,
        xy: Optional[Tuple[float, float]] = None,
        kelvin: Optional[int] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {}
        if on is not None:
            body["on"] = {"on": bool(on)}
        if brightness_pct is not None:
            body["dimming"] = {"brightness": self.pct_to_brightness(brightness_pct)}
            body.setdefault("on", {"on": True})
        if xy is not None:
            x, y = float(xy[0]), float(xy[1])
            body["color"] = {"xy": {"x": x, "y": y}}
            body.setdefault("on", {"on": True})
        if kelvin is not None:
            mirek = self.kelvin_to_mirek(kelvin)
            body["color_temperature"] = {"mirek": mirek}
            body.setdefault("on", {"on": True})

        return self._put(f"/clip/v2/resource/light/{light_id}", body)

    # ---------- convenience: room views ----------
    def room_summary(self) -> List[Dict[str, Any]]:
        """
        Returns list of rooms with:
          id, name, light_count, has_color (any light has color capability)
        """
        rms = self.rooms()
        map_rl = self.map_rooms_to_lights()
        result = []
        for rm in rms:
            rid = self.rid(rm)
            lights = map_rl.get(rid, [])
            has_color = any(self.is_color_capable(lt) for lt in lights)
            result.append({
                "id": rid,
                "name": self.name(rm),
                "light_count": len(lights),
                "has_color": has_color,
            })
        return result

    def lights_summary(self, room_identifier: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        All lights, or only lights in a room.
        """
        lts = self.lights()
        if room_identifier:
            rm = self.find_room(room_identifier)
            if not rm:
                return []
            room_rid = self.rid(rm)
            room_map = self.map_rooms_to_lights()
            room_lights = {self.rid(lt): lt for lt in room_map.get(room_rid, [])}
            lts = [lt for lt in lts if self.rid(lt) in room_lights]

        return [self.light_state_view(lt) for lt in lts]

    def room_state(self, room_identifier: str) -> Optional[Dict[str, Any]]:
        rm = self.find_room(room_identifier)
        if not rm:
            return None
        gl = self.grouped_light_for_room(self.rid(rm))
        if not gl:
            return None
        return self.grouped_light_state_view(gl)
