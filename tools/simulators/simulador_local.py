import argparse
import json
import time

import numpy as np
import paho.mqtt.client as mqtt

# MQTT configuration
MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
MQTT_KEEPALIVE = 60

# Simulation configuration
DEVICES = ("A", "B", "C")
SAMPLE_RATE = 50
SAMPLE_INTERVAL = 1 / SAMPLE_RATE

NOISE_STD = 0.02
VIBRATION_AMPLITUDE = 0.8

rng = np.random.default_rng()


def generate_acceleration(device_id, mode, elapsed):
    """Generate simulated acceleration measurements."""

    acceleration = rng.normal(0, NOISE_STD, size=3)

    if mode == "golpe":
        if device_id == "A" and 12 <= elapsed < 12.3:
            acceleration += rng.normal(
                0, VIBRATION_AMPLITUDE, size=3
            )

    elif mode == "sacudida" and 12 <= elapsed < 15:
        acceleration += rng.normal(
            0, VIBRATION_AMPLITUDE, size=3
        )

    return {
        "x": round(float(acceleration[0]), 6),
        "y": round(float(acceleration[1]), 6),
        "z": round(float(acceleration[2]), 6),
    }


def build_message(device_id, acceleration):
    """Build an accelerometer MQTT message."""

    return {
        "deviceId": device_id,
        "payload": [
            {
                "name": "accelerometer",
                "time": time.time_ns(),
                "values": acceleration,
            }
        ],
    }


def run_simulation(mode, duration):
    """Publish measurements from three simulated devices."""

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="sismofog-local-simulator",
    )

    client.connect(
        MQTT_HOST,
        MQTT_PORT,
        MQTT_KEEPALIVE,
    )

    client.loop_start()

    print("SismoFog - Local simulator")
    print(f"Mode: {mode}")
    print(f"Devices: {', '.join(DEVICES)}")
    print(f"Sample rate: {SAMPLE_RATE} Hz")
    print(f"Duration: {duration} seconds")

    start_time = time.monotonic()
    next_sample = start_time
    published = 0

    try:
        while True:
            elapsed = time.monotonic() - start_time

            if elapsed >= duration:
                break

            for device_id in DEVICES:
                acceleration = generate_acceleration(
                    device_id,
                    mode,
                    elapsed,
                )

                message = build_message(
                    device_id,
                    acceleration,
                )

                topic = f"sismo/{device_id}/acc"

                result = client.publish(
                    topic,
                    json.dumps(message),
                    qos=0,
                )

                if result.rc == mqtt.MQTT_ERR_SUCCESS:
                    published += 1

            next_sample += SAMPLE_INTERVAL

            time.sleep(
                max(0, next_sample - time.monotonic())
            )

    except KeyboardInterrupt:
        print("\nSimulation interrupted")

    finally:
        client.disconnect()
        client.loop_stop()

        print("Simulation finished")
        print(f"Messages queued: {published}")


def main():
    parser = argparse.ArgumentParser(
        description="SismoFog local IoT simulator"
    )

    parser.add_argument(
        "--modo",
        choices=["reposo", "golpe", "sacudida"],
        default="reposo",
    )

    parser.add_argument(
        "--duracion",
        type=int,
        default=20,
    )

    args = parser.parse_args()

    if args.duracion <= 0:
        parser.error("--duracion must be greater than zero")

    run_simulation(
        mode=args.modo,
        duration=args.duracion,
    )


if __name__ == "__main__":
    main()