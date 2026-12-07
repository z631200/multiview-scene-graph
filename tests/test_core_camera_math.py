"""scene_graph.core.camera_math: AI2-THOR camera conventions and projection."""

import math
import unittest

from scene_graph.core.camera_math import Camera, vertical_fov_for, yaw_towards


def camera(yaw=0, pitch=0, width=1600, height=1600, fov=90):
    return Camera(position=(0, 1, 0), yaw=yaw, pitch=pitch, vertical_fov=fov,
                  image_width=width, image_height=height)


class CameraMathTests(unittest.TestCase):
    def test_yaw_zero_faces_positive_z_and_right_is_positive_x(self):
        cam = camera()
        self.assertEqual(cam.to_camera((0, 1, 2)), (0.0, 0.0, 2.0))
        self.assertEqual(cam.to_camera((1, 1, 2))[0], 1.0)
        self.assertEqual(cam.horizontal_position((0, 1, 2)), 0.5)
        self.assertLess(cam.horizontal_position((-1, 1, 2)), 0.5)

    def test_yaw_ninety_faces_positive_x(self):
        cam = camera(yaw=90)
        right, up, forward = cam.to_camera((2, 1, 0))
        self.assertEqual((right, up, forward), (0.0, 0.0, 2.0))
        self.assertGreater(cam.to_camera((2, 1, -1))[0], 0)  # -Z is on the right

    def test_behind_and_camera_plane_are_not_scorable(self):
        cam = camera()
        self.assertIsNone(cam.horizontal_position((0, 1, -1)))
        self.assertIsNone(cam.horizontal_position((3, 1, 0)))
        self.assertIsNone(cam.pixel((0, 1, -1)))

    def test_positive_pitch_looks_down(self):
        cam = camera(pitch=30)
        below = (0, 1 - math.tan(math.radians(30)), 1)
        right, up, forward = cam.to_camera(below)
        self.assertAlmostEqual(up, 0, places=12)
        self.assertGreater(forward, 0)

    def test_edges_of_frame_with_ninety_degree_fov(self):
        cam = camera()
        self.assertAlmostEqual(cam.horizontal_position((1, 1, 1)), 1.0)
        self.assertAlmostEqual(cam.horizontal_position((-1, 1, 1)), 0.0)
        column, row = cam.pixel((0, 2, 1))
        self.assertAlmostEqual(column, 800)
        self.assertAlmostEqual(row, 0)

    def test_distance_and_yaw_towards(self):
        cam = camera()
        self.assertEqual(cam.distance((3, 5, 0)), 5.0)
        self.assertEqual(yaw_towards((0, 0, 0), (0, 0, 5)), 0.0)
        self.assertEqual(yaw_towards((0, 0, 0), (5, 0, 0)), 90.0)
        self.assertEqual(yaw_towards((0, 0, 0), (0, 0, -5)), 180.0)
        with self.assertRaises(ValueError):
            yaw_towards((1, 0, 1), (1, 3, 1))

    def test_same_horizontal_fov_for_other_aspect_ratio(self):
        square = camera(fov=90)
        vertical = vertical_fov_for(square.horizontal_fov, 1920, 1080)
        wide = camera(width=1920, height=1080, fov=vertical)
        self.assertAlmostEqual(wide.horizontal_fov, square.horizontal_fov)

    def test_invalid_camera_values(self):
        for kwargs in (dict(fov=0), dict(fov=180), dict(width=0), dict(yaw=float("nan"))):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                camera(**kwargs)


if __name__ == "__main__":
    unittest.main()
