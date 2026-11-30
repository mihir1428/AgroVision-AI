<?php
namespace Tests\Feature;

use App\Models\Prediction;
use App\Models\User;
use App\Services\PlantDiseaseAiService;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Storage;
use Tests\TestCase;

class CropConfirmationTest extends TestCase
{
    use RefreshDatabase;

    private function mangoResponse(float $score = .929): array
    {
        return [
            'predicted_class'=>'Mango___healthy','confidence'=>$score,
            'top_predictions'=>[['class'=>'Mango___healthy','confidence'=>$score,'within_crop_confidence'=>1.0]],
            'crop_pipeline'=>['method'=>'joint_class_probability_aggregation','plant_class'=>'Mango','plant_confidence'=>$score,'disease_confidence'=>1.0,'crop_predictions'=>[['crop'=>'Mango','confidence'=>$score],['crop'=>'Banana','confidence'=>1-$score]],'independent_plant_model'=>false],
            'model_version'=>'agrovision-mobilenetv3-tflite-v2','is_demo'=>false
        ];
    }

    public function test_manual_banana_disagreement_is_not_a_mango_diagnosis(): void
    {
        Storage::fake('public');
        config(['queue.default'=>'sync','services.realtime.enabled'=>false,'services.ai.allow_demo_fallback'=>false]);
        Http::fake(['*/predict'=>Http::response($this->mangoResponse())]);
        $user=User::factory()->create(['language'=>'en']);
        $this->actingAs($user)->get('/scan')->assertOk()->assertSee('Auto detect')->assertSee('Banana');
        $this->post('/scan',['selected_crop'=>'Banana','leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertRedirect();
        $p=Prediction::where('user_id',$user->id)->latest()->firstOrFail();
        $this->assertSame('Banana',$p->selected_crop);
        $this->assertSame('completed',$p->status);
        $this->assertTrue($p->isInconclusive());
        $this->assertNull($p->disease_id);
        $this->assertSame('Mango___healthy',$p->raw_response['crop_confirmation']['original_class']);
        $this->get(route('predictions.show',$p))->assertOk()->assertSee('Selected crop and AI result disagree.')->assertDontSee('Disease Information')->assertDontSee('92.9%');
        $this->getJson(route('predictions.status',$p))->assertOk()->assertJsonPath('confidence',null)->assertJsonPath('inconclusive',true);
    }

    public function test_api_selected_crop_and_auto_are_distinct(): void
    {
        Http::fake(['*/predict'=>Http::response($this->mangoResponse())]);
        $this->postJson('/api/predict',['selected_crop'=>'Banana','leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertOk()
            ->assertJsonPath('prediction.inconclusive',true)->assertJsonPath('prediction.confidence',null)->assertJsonPath('disease',null);
        $this->postJson('/api/predict',['selected_crop'=>'Mango','leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertOk()
            ->assertJsonPath('prediction.class','Mango___healthy')->assertJsonPath('prediction.crop_confirmation.matched',true);
        $this->postJson('/api/predict',['leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertOk()
            ->assertJsonPath('prediction.class','Mango___healthy')->assertJsonPath('prediction.crop_confirmation',null);
        $this->postJson('/api/predict',['selected_crop'=>'Jackfruit','leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertUnprocessable();
    }

    public function test_low_confidence_api_withholds_guidance(): void
    {
        Http::fake(['*/predict'=>Http::response($this->mangoResponse(.40))]);
        $this->postJson('/api/predict',['leaf_image'=>UploadedFile::fake()->image('leaf.jpg',224,224)])->assertOk()->assertJsonPath('disease',null);
    }

    public function test_production_never_generates_demo_when_ai_is_unavailable(): void
    {
        $this->app->instance('env','production');
        config(['services.ai.allow_demo_fallback'=>true]);
        Http::fake(['*/predict'=>Http::response([],503)]);
        $this->expectException(\RuntimeException::class);
        app(PlantDiseaseAiService::class)->predict(UploadedFile::fake()->image('leaf.jpg',224,224));
    }
}
