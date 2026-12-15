# CARMA Messenger CDASim Integration Scenario

## Introduction

This **CARMA Config** includes the docker-compose and configuration file setup for the **CARMA Messenger CDASim Integration Scenario**.

## Scenario Description

This CARMA Configuration Image creates a **XIL** (Anything-In-the-Loop) scenario which includes **CARLA**, **SUMO** , **NS3** (CV2X Model), a **Virtual Signal Controller**, **CARMA Streets**, **CARMA Cloud** and **CARMA Platform**. The scenario configured is meant to show base basic CDASim functionality along with the new developed **CARMA Messenger** integration. **CARMA Cloud** is a cloud application used to maintain and provide traffic controls for autonomous vehicles to use to update their local maps. The diagrams below illustrate the configured scenario including vehicle routes and infrastructure location. **CARMA Messenger** is a standalone research platform which is aimed to deploy on non-automated entities who participate in the transportation system, including first responders, transit vehicles, law enforcement vehicles, and pedestrians.


![Alt text](docs/town04_diagram.png)

![Alt text](docs/scenario_diagram.png)

## Simulators

| Simulator      | Version |
| ----------- | ----------- |
| CARLA      | 0.9.10       |
| SUMO      | 1.15       |

## Deployment Instructions

1) Copy all files in the `cdasim_config/route_config` directory to  directory to `/opt/carma/routes/` and to `/opt/carma-messenger/messenger_1/routes/`
2) Copy the osm map in `cdasim_config/carma/` directory to `/opt/carma/maps/` and create a symbolic link to it named `vector_map.osm`

3) Build Virtual Signal Controller image locally (see instructions in [Setup CARMA Config](https://usdot-carma.atlassian.net/wiki/spaces/CRMSIM/pages/2526937089/Setup+Instructions+Documentation+CARMA-Streets+Integration) step 1 )
4) Install carma-script extension (see instructions in [Setup CARMA Scripts](https://usdot-carma.atlassian.net/wiki/spaces/CRMPLT/pages/488472599/Setup+CARMA+Platform+Runtime))
5) Build or pull carma-config image and run `carma config set <image_name>`
6) Create a symlink from `carma-messenger-config/example_calibration_folder/vehicle` to `/opt/carma-messenger/messenger_1/vehicle`.
7) Navigate to the `cdasim_config/` directory and run the `start_simulation` script
8) To stop the simulation simply run the `stop_simulation` script in the same directory (ensure any kafka data from carma streets is collected before stopping simulation)
9) This scenario can generate a lot of logged data, using the `clear_logs` script in the same directory will clear **CDASim**, **CARMA Streets**, **CARMA Platform Logs**, **CARMA Messenger** and **CARMA Cloud** logs.

# EVC and V2X Hub Configuration

## Econolite Virtual Controller (EVC) Configuration

The Econolite Virtual Controller (EVC) is configured to communicate with V2X-Hub using UDP for SPaT broadcast and SNMP for controller communication.

### SPAT Output Configuration

| Configuration | Value |
|--------------|--------|
| SPAT IP | 172.4.0.2 |
| SPAT Port | 6053 |
| SNMP Port | 1515 |

## V2X Hub Configuration

The V2X-Hub instance is configured to receive SPaT from the EVC and publish it internally to CARMA components.

### V2X Hub Enabled Plugins

- SPAT Plugin

### SPAT Plugin Configuration

| Plugin | Configuration | Value |
|--------|---------------|--------|
| SPAT | Local_IP | 172.4.0.2 |
| SPAT | Local_UDP_PORT | 6053 |
| SPAT | TSC_IP | 172.4.0.4 |
| SPAT | TSC_Remote_SNMP_Port | 1515 |



# TRB 2027 Demo Screen

## Scenario Overview

[docs/trb27_scenario_overview.png](docs/trb27_scenario_overview.png) is a
top-down CARLA view that orients the audience: [1] where the CARMA vehicle
starts, [2] the fire truck and [3] where the pedestrian crosses. Up in the image
is the demo camera's heading. Open it as its own window over the camera feed,
for example:

```bash
eog docs/trb27_scenario_overview.png
```

<img src="docs/trb27_scenario_overview.png" alt="TRB 2027 scenario overview" width="360">

After moving an actor, regenerate it with
[docs/capture_scenario_overview.py](docs/capture_scenario_overview.py) (usage in
its docstring). The fire truck position is read from
`cdasim_config/scenario-runner/trb_2027.py`.

## Guidance Engage Timer

The `guidance-engage-timer` service shows `ENGAGED` and the timer 8 s after
guidance engages (the vehicle starts moving about 10 s after engaging), and
what yield is reacting to on the route, such as `PEDESTRIAN DETECTED` or
`ROADWAY CLEAR`. Rebuild `guidance-engage-timer:local` from
carma-developer-tools after updating it.
