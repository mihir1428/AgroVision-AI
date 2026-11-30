import unittest

from crop_pipeline import crop_first_prediction


class CropPipelineTests(unittest.TestCase):
    CLASSES = [
        "Tomato___healthy", "Tomato___Early_blight", "Tomato___Late_blight",
        "Corn___healthy", "Corn___Common_rust", "Pepper___Bacterial_spot",
    ]

    def test_aggregate_crop_before_selecting_disease(self):
        # Individually Pepper is the largest class, but Tomato's summed
        # probability is higher: crop-first predicts Tomato.
        result = crop_first_prediction(
            self.CLASSES,
            [0.19, 0.17, 0.16, 0.05, 0.08, 0.35],
        )
        self.assertEqual(result["crop_pipeline"]["plant_class"], "Tomato")
        self.assertAlmostEqual(result["crop_pipeline"]["plant_confidence"], 0.52)
        self.assertEqual(result["predicted_class"], "Tomato___healthy")
        self.assertTrue(all(
            item["class"].startswith("Tomato___")
            for item in result["top_predictions"]
        ))
        self.assertAlmostEqual(
            result["crop_pipeline"]["disease_confidence"],
            0.19 / 0.52,
        )
        self.assertAlmostEqual(result["confidence"], 0.19)

    def test_two_class_crop_has_only_two_disease_options(self):
        result = crop_first_prediction(
            self.CLASSES, [0.1, 0.1, 0.1, 0.03, 0.04, 0.63]
        )
        self.assertEqual(result["crop_pipeline"]["plant_class"], "Pepper")
        self.assertEqual(len(result["top_predictions"]), 1)
        self.assertAlmostEqual(result["top_predictions"][0]["within_crop_confidence"], 1.0)

    def test_invalid_probabilities_fail_safely(self):
        with self.assertRaises(ValueError):
            crop_first_prediction(["Tomato___healthy"], [0.0])
        with self.assertRaises(ValueError):
            crop_first_prediction(["Tomato___healthy"], [0.1, 0.9])


if __name__ == "__main__":
    unittest.main()
