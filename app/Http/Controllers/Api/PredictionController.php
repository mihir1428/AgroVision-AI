<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Models\Disease;
use App\Services\PlantDiseaseAiService;
use App\Support\LocalizedDisease;
use App\Support\PredictionSafety;
use Illuminate\Support\Facades\App;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

class PredictionController extends Controller
{
    public function __invoke(Request $request, PlantDiseaseAiService $ai): JsonResponse
    {
        App::setLocale($request->query('lang') === 'bn' ? 'bn' : 'en');

        $request->validate([
            'selected_crop' => PredictionSafety::selectedRule(),
            'leaf_image' => ['required', 'image', 'mimes:jpg,jpeg,png,webp', 'max:8192'],
        ]);

        $result = PredictionSafety::confirm($ai->predict($request->file('leaf_image')), $request->input('selected_crop') ?: null);
        $inconclusive = PredictionSafety::isInconclusive($result['predicted_class']);
        $guidanceAllowed = PredictionSafety::mayShowGuidance($result['predicted_class'], $result['confidence'], $result['is_demo'], $result['top_predictions'], $result['raw']['crop_pipeline'] ?? null);
        $disease = $inconclusive ? null : Disease::where('class_key', $result['predicted_class'])
            ->where('is_active', true)
            ->first();

        return response()->json([
            'language' => App::getLocale(),
            'prediction' => [
                'class' => $result['predicted_class'],
                'display_name' => LocalizedDisease::name($disease, $result['predicted_class']),
                'confidence' => $inconclusive ? null : $result['confidence'],
                'inconclusive' => $inconclusive,
                'reason' => $result['raw']['reason'] ?? null,
                'crop_confirmation' => $result['raw']['crop_confirmation'] ?? null,
                'confidence_label' => __($inconclusive ? PredictionSafety::resultLabel($result['predicted_class']) : $ai->confidenceLabel($result['confidence'])),
                'top_predictions' => array_map(static function (array $row): array {
                    $row['display_name'] = LocalizedDisease::name(null, $row['class'] ?? null);
                    return $row;
                }, $result['top_predictions']),
                'crop_pipeline' => $inconclusive ? null : ($result['raw']['crop_pipeline'] ?? null),
                'model_version' => $result['model_version'],
                'is_demo' => $result['is_demo'],
            ],
            'disease' => $guidanceAllowed && $disease ? [
                'crop_name' => $disease->crop_name,
                'disease_name' => $disease->disease_name,
                'display_name' => LocalizedDisease::name($disease),
                'scientific_name' => $disease->scientific_name,
                'description' => LocalizedDisease::field($disease, 'description'),
                'symptoms' => LocalizedDisease::field($disease, 'symptoms'),
                'cause' => LocalizedDisease::field($disease, 'cause'),
                'prevention' => LocalizedDisease::field($disease, 'prevention'),
                'management' => LocalizedDisease::field($disease, 'management'),
            ] : null,
        ]);
    }
}
