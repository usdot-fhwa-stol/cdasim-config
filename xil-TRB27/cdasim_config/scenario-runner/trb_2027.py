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
Spawns a parked firetruck in Town10 for the TRB2027 Cooperative
Perception demo, covers its front badges, and places six traffic cones.

Connects to CARLA directly, spawns the firetruck once, and stays alive --
no scenario lifecycle to manage.
"""

import time

import carla

CARLA_HOST = "localhost"
CARLA_PORT = 2000
CONNECT_RETRY_INTERVAL_SECONDS = 2.0
CONNECT_TIMEOUT_SECONDS = 10.0

# After a map (re)load, the level needs a moment to finish streaming in
# before actors can be spawned -- spawning too soon reliably throws CARLA's
# generic "RuntimeError: std::exception" from spawn_actor().
MAP_LOAD_SETTLE_SECONDS = 5.0
SPAWN_RETRY_INTERVAL_SECONDS = 2.0
SPAWN_RETRY_ATTEMPTS = 10

TOWN_NAME = "Town10HD_Opt"
FIRE_TRUCK_BLUEPRINT = "vehicle.firetruck.actors"
FIRE_TRUCK_ROLE_NAME = "fire_truck"

# Park one meter ahead of the original position, toward the crosswalk.
FIRE_TRUCK_LOCATION = carla.Location(x=-41.5, y=43.3, z=0.2)
FIRE_TRUCK_ROTATION = carla.Rotation(yaw=270.0)

# Firetruck local coordinates: forward, height, half-width, strip thickness
# and number of strips. Stacked thin lines keep each cover flush to its badge.
BADGE_MASKS = (
    (3.98, 1.425, 0.19, 0.055, 7),
    (3.92, 1.94, 0.043, 0.035, 3),
)
BADGE_MASK_REFRESH_SECONDS = 0.5
BADGE_MASK_LIFETIME_SECONDS = 2.0

TRAFFIC_CONE_BLUEPRINT = "static.prop.constructioncone"
# Forward and right offsets in meters, relative to the firetruck.
TRAFFIC_CONE_OFFSETS = (
    (4.95, -1.35),
    (4.95, -0.45),
    (4.95, 0.45),
    (4.95, 1.35),
    (0.0, -1.95),
    (-2.7, -1.95),
)


def connect_to_carla() -> carla.Client:
    """
    Connect to the CARLA server, retrying until it's actually ready rather
    than failing immediately. This script can start running before the
    rest of the simulation stack (cdasim, CARLA itself) has finished
    coming up.
    """
    while True:
        try:
            client = carla.Client(CARLA_HOST, CARLA_PORT)
            client.set_timeout(CONNECT_TIMEOUT_SECONDS)
            client.get_world()
            return client
        except RuntimeError as exc:
            print(f"Waiting for CARLA server ({exc}), retrying...")
            time.sleep(CONNECT_RETRY_INTERVAL_SECONDS)


def spawn_fire_truck(world: carla.World) -> carla.Vehicle:
    """
    Spawn the firetruck, retrying on failure. A freshly loaded/streamed
    level can reject spawn_actor() calls for a few seconds with a generic
    RuntimeError even once the world object itself is reachable, so this
    retries rather than treating the first failure as fatal.
    """
    blueprint_library = world.get_blueprint_library()
    fire_truck_bp = blueprint_library.find(FIRE_TRUCK_BLUEPRINT)
    fire_truck_bp.set_attribute("role_name", FIRE_TRUCK_ROLE_NAME)
    spawn_transform = carla.Transform(FIRE_TRUCK_LOCATION, FIRE_TRUCK_ROTATION)

    for attempt in range(1, SPAWN_RETRY_ATTEMPTS + 1):
        try:
            return world.spawn_actor(fire_truck_bp, spawn_transform)
        except RuntimeError as exc:
            print(
                f"spawn_actor failed (attempt {attempt}/{SPAWN_RETRY_ATTEMPTS}): "
                f"{exc}, retrying..."
            )
            time.sleep(SPAWN_RETRY_INTERVAL_SECONDS)

    raise RuntimeError(
        f"Failed to spawn firetruck after {SPAWN_RETRY_ATTEMPTS} attempts"
    )


def front_badge_masks(fire_truck: carla.Vehicle) -> list[tuple[carla.Location, carla.Location, float]]:
    transform = fire_truck.get_transform()
    masks = []
    for forward, center_height, half_width, thickness, strips in BADGE_MASKS:
        for index in range(strips):
            height = center_height + (index - (strips - 1) / 2) * thickness * 0.95
            start = transform.transform(carla.Location(x=forward, y=-half_width, z=height))
            end = transform.transform(carla.Location(x=forward, y=half_width, z=height))
            masks.append((start, end, thickness))
    return masks


def spawn_cones(
    world: carla.World, fire_truck_transform: carla.Transform, cones: list[carla.Actor]
) -> None:
    blueprint = world.get_blueprint_library().find(TRAFFIC_CONE_BLUEPRINT)
    for forward, right in TRAFFIC_CONE_OFFSETS:
        probe = fire_truck_transform.transform(carla.Location(x=forward, y=right, z=1.0))
        ground = world.ground_projection(probe, 3.0)
        if ground is None:
            raise RuntimeError(f"No ground found for the traffic cone at {probe}.")
        location = ground.location
        location.z += 0.01
        cone = world.spawn_actor(blueprint, carla.Transform(location))
        cones.append(cone)
        cone.set_simulate_physics(False)


def main() -> None:
    client = connect_to_carla()
    world = client.get_world()

    if TOWN_NAME not in world.get_map().name:
        print(f"Switching server map to {TOWN_NAME}...")
        world = client.load_world(TOWN_NAME)
        print(f"Waiting {MAP_LOAD_SETTLE_SECONDS}s for the level to settle...")
        time.sleep(MAP_LOAD_SETTLE_SECONDS)

    fire_truck = spawn_fire_truck(world)
    cones: list[carla.Actor] = []

    try:
        # Disable physics so the firetruck stays at the scenario transform.
        fire_truck.set_simulate_physics(False)
        spawn_transform = carla.Transform(FIRE_TRUCK_LOCATION, FIRE_TRUCK_ROTATION)
        fire_truck.set_transform(spawn_transform)
        badge_masks = front_badge_masks(fire_truck)
        spawn_cones(world, spawn_transform, cones)

        print(
            f"Firetruck (id={fire_truck.id}) spawned and held static at "
            f"{FIRE_TRUCK_LOCATION} with {len(cones)} traffic cones."
        )

        while True:
            # Each cover renders in world space and expires after the script stops.
            for start, end, thickness in badge_masks:
                world.debug.draw_line(
                    start,
                    end,
                    thickness=thickness,
                    color=carla.Color(0, 0, 0),
                    life_time=BADGE_MASK_LIFETIME_SECONDS,
                )
            time.sleep(BADGE_MASK_REFRESH_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        client.apply_batch_sync([carla.command.DestroyActor(actor.id) for actor in [*cones, fire_truck]])


if __name__ == "__main__":
    main()
