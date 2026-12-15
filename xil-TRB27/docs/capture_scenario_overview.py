#!/usr/bin/env python3
# Copyright 2026 Leidos
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
Capture the labeled top-down CARLA image of the TRB2027 scenario that is shown
over the camera feed during the demo: [1] CARMA vehicle start, [2] fire truck,
[3] pedestrian crossing.

The script loads Town10HD_Opt and spawns its own copies of the actors, so run
it against a CARLA 0.10 server that is not running the demo. From xil-TRB27/:

    docker run -d --name trb27-overview-carla --gpus all --network host \\
        carlasim/carla:0.10.0 bash -c "./CarlaUnreal.sh -RenderOffScreen -nosound"
    docker run --rm --network host --user "$(id -u):$(id -g)" \\
        -v "$PWD":/xil -w /xil \\
        -v /usr/share/fonts/truetype/dejavu:/fonts:ro \\
        --entrypoint python3 usdotfhwastolcandidate/scenario-runner:trb-2027 \\
        docs/capture_scenario_overview.py
    docker rm -f trb27-overview-carla

The image is drawn with +y up, which matches the demo spectator camera's
heading, so the vehicle drives from the top of the image toward the bottom.
"""

import argparse
import math
import sys
import time
from pathlib import Path

import carla
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.dont_write_bytecode = True
sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "cdasim_config" / "scenario-runner")
)
from trb_2027 import (  # noqa: E402
    FIRE_TRUCK_BLUEPRINT,
    FIRE_TRUCK_LOCATION,
    FIRE_TRUCK_ROTATION,
    TOWN_NAME,
)

# CARLA frame. CARMA's map frame is the CARLA frame with y negated.
# spawn_point of carma-carla-integration_1 in docker-compose.yml.
VEHICLE_BLUEPRINT = "vehicle.mini.cooper"
VEHICLE_START = carla.Location(x=-44.83, y=109.8)
VEHICLE_ROTATION = carla.Rotation(yaw=270.0)
# Median PEDESTRIAN position on /environment/fused_external_objects over the
# 2026-12-15 demo run: map (-46.28, -37.09).
PEDESTRIAN_BLUEPRINT = "walker.pedestrian.0015"
PEDESTRIAN_LOCATION = carla.Location(x=-46.28, y=37.09)
PEDESTRIAN_ROTATION = carla.Rotation(yaw=180.0)

IMAGE_WIDTH = 1200
IMAGE_HEIGHT = 1600
# A high, narrow camera keeps buildings from leaning over the road.
CAMERA_ALTITUDE_M = 300.0
GROUND_WIDTH_M = 70.0
VIEW_CENTER = carla.Location(x=-44.0, y=74.0)
SETTLE_SECONDS = 5.0

VEHICLE_COLOR = (54, 163, 255)
FIRE_TRUCK_COLOR = (255, 77, 77)
PEDESTRIAN_COLOR = (255, 159, 28)


def road_height(world_map: carla.Map, location: carla.Location) -> float:
    return world_map.get_waypoint(location).transform.location.z


def spawn_static(world, blueprint_id, location, rotation, height_above_road):
    """Spawn an actor with physics off, standing on the road surface."""
    blueprint = world.get_blueprint_library().find(blueprint_id)
    if blueprint.has_attribute("role_name"):
        blueprint.set_attribute("role_name", "trb27_overview")
    z = road_height(world.get_map(), location)
    spawn = carla.Transform(carla.Location(location.x, location.y, z + 1.0), rotation)
    actor = world.spawn_actor(blueprint, spawn)
    actor.set_simulate_physics(False)
    actor.set_transform(
        carla.Transform(
            carla.Location(location.x, location.y, z + height_above_road), rotation
        )
    )
    return actor


def camera_transform() -> carla.Transform:
    # Looking straight down, the camera's yaw is the image's up direction.
    return carla.Transform(
        carla.Location(VIEW_CENTER.x, VIEW_CENTER.y, CAMERA_ALTITUDE_M),
        carla.Rotation(pitch=-90.0, yaw=90.0),
    )


def camera_fov_deg() -> float:
    return math.degrees(2.0 * math.atan(GROUND_WIDTH_M / 2.0 / CAMERA_ALTITUDE_M))


def capture(world: carla.World) -> Image.Image:
    blueprint = world.get_blueprint_library().find("sensor.camera.rgb")
    blueprint.set_attribute("image_size_x", str(IMAGE_WIDTH))
    blueprint.set_attribute("image_size_y", str(IMAGE_HEIGHT))
    blueprint.set_attribute("fov", f"{camera_fov_deg():.4f}")
    # Without these the default depth of field focuses ~10 m out and blurs
    # the ground from this altitude.
    sharp = {
        "focal_distance": f"{CAMERA_ALTITUDE_M * 100.0:.0f}",  # cm
        "fstop": "22.0",
        "blur_amount": "0.0",
        "motion_blur_intensity": "0.0",
    }
    for name, value in sharp.items():
        if blueprint.has_attribute(name):
            blueprint.set_attribute(name, value)

    latest = {}
    camera = world.spawn_actor(blueprint, camera_transform())
    camera.listen(lambda image: latest.update(frame=image))
    try:
        # Let streaming and auto exposure settle, then take the newest frame.
        time.sleep(SETTLE_SECONDS)
        deadline = time.monotonic() + 30.0
        while "frame" not in latest:
            if time.monotonic() > deadline:
                raise RuntimeError("No image from the overview camera")
            time.sleep(0.1)
        frame = latest["frame"]
    finally:
        camera.stop()
        camera.destroy()

    bgra = np.frombuffer(frame.raw_data, dtype=np.uint8).reshape(
        (frame.height, frame.width, 4)
    )
    return Image.fromarray(bgra[:, :, 2::-1].copy())


def to_pixel(location: carla.Location) -> tuple:
    """Project a world location into the overview camera image."""
    focal = IMAGE_WIDTH / (2.0 * math.tan(math.radians(camera_fov_deg()) / 2.0))
    point = np.array(camera_transform().get_inverse_matrix()) @ np.array(
        [location.x, location.y, location.z, 1.0]
    )
    # CARLA camera axes (x forward, y right, z up) to image axes.
    right, down, forward = point[1], -point[2], point[0]
    return (
        IMAGE_WIDTH / 2.0 + focal * right / forward,
        IMAGE_HEIGHT / 2.0 + focal * down / forward,
    )


def load_font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size=size)


def draw_arrow(draw, start, end, color, width):
    draw.line([start, end], fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    head = width * 3.0
    left = (end[0] - head * math.cos(angle - 0.5), end[1] - head * math.sin(angle - 0.5))
    right = (end[0] - head * math.cos(angle + 0.5), end[1] - head * math.sin(angle + 0.5))
    draw.polygon([end, left, right], fill=color)


def draw_label(draw, font, number, text, anchor, color, offset):
    """Ring the actor and draw a numbered label at anchor + offset."""
    ax, ay = anchor
    ring = 22
    draw.ellipse([ax - ring, ay - ring, ax + ring, ay + ring], outline=color, width=6)

    badge = 30
    padding = 14
    text_box = draw.textbbox((0, 0), text, font=font)
    text_width = text_box[2] - text_box[0]
    pill_width = padding + 2 * badge + padding + text_width + padding * 2
    pill_height = 2 * badge + 2 * padding
    # offset places the pill's center relative to the actor.
    left = ax + offset[0] - pill_width / 2
    top = ay + offset[1] - pill_height / 2
    center = (left + pill_width / 2, top + pill_height / 2)

    # Leader line from the ring to the pill.
    angle = math.atan2(center[1] - ay, center[0] - ax)
    draw.line(
        [(ax + ring * math.cos(angle), ay + ring * math.sin(angle)), center],
        fill=color,
        width=5,
    )
    draw.rounded_rectangle(
        [left, top, left + pill_width, top + pill_height],
        radius=pill_height / 2,
        fill=(16, 20, 28, 230),
        outline=color,
        width=4,
    )
    badge_center = (left + padding + badge, top + pill_height / 2)
    draw.ellipse(
        [
            badge_center[0] - badge,
            badge_center[1] - badge,
            badge_center[0] + badge,
            badge_center[1] + badge,
        ],
        fill=color,
    )
    draw.text(badge_center, str(number), font=font, fill=(16, 20, 28), anchor="mm")
    draw.text(
        (badge_center[0] + badge + padding, top + pill_height / 2),
        text,
        font=font,
        fill=(255, 255, 255),
        anchor="lm",
    )


def annotate(image: Image.Image, world_map: carla.Map, font_path: str) -> Image.Image:
    def ground(location):
        return carla.Location(location.x, location.y, road_height(world_map, location))

    vehicle = to_pixel(ground(VEHICLE_START))
    fire_truck = to_pixel(ground(FIRE_TRUCK_LOCATION))
    pedestrian = to_pixel(ground(PEDESTRIAN_LOCATION))

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = load_font(font_path, 40)

    # Direction of travel, from just past the start to short of the truck.
    draw_arrow(
        draw,
        (vehicle[0], vehicle[1] + 70),
        (vehicle[0], fire_truck[1] - 110),
        (255, 255, 255, 170),
        12,
    )
    draw_label(draw, font, 1, "CARMA vehicle start", vehicle, VEHICLE_COLOR, (-150, -110))
    draw_label(draw, font, 2, "Fire truck", fire_truck, FIRE_TRUCK_COLOR, (-260, -40))
    draw_label(draw, font, 3, "Pedestrian", pedestrian, PEDESTRIAN_COLOR, (250, 90))

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=2000)
    parser.add_argument("--output", default="docs/trb27_scenario_overview.png")
    parser.add_argument("--raw-output", help="Also save the unlabeled capture here")
    parser.add_argument("--font", default="/fonts/DejaVuSans-Bold.ttf")
    args = parser.parse_args()

    client = carla.Client(args.host, args.port)
    client.set_timeout(120.0)
    world = client.get_world()
    if not world.get_map().name.endswith(TOWN_NAME):
        world = client.load_world(TOWN_NAME)
    world.set_weather(carla.WeatherParameters.ClearNoon)

    actors = []
    try:
        actors.append(
            spawn_static(world, FIRE_TRUCK_BLUEPRINT, FIRE_TRUCK_LOCATION, FIRE_TRUCK_ROTATION, 0.0)
        )
        actors.append(
            spawn_static(world, VEHICLE_BLUEPRINT, VEHICLE_START, VEHICLE_ROTATION, 0.0)
        )
        # A walker's origin is at the center of its collision capsule.
        actors.append(
            spawn_static(world, PEDESTRIAN_BLUEPRINT, PEDESTRIAN_LOCATION, PEDESTRIAN_ROTATION, 0.95)
        )
        raw = capture(world)
    finally:
        for actor in actors:
            actor.destroy()

    if args.raw_output:
        raw.save(args.raw_output)
    annotate(raw, world.get_map(), args.font).save(args.output)
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
