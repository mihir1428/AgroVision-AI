<?php
namespace Tests\Feature;
use App\Models\Disease;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\TestCase;
class V2ModelIntegrationTest extends TestCase
{
    use RefreshDatabase;
    public function test_all_new_labels_have_active_bilingual_records(): void
    {
        $labels = json_decode(file_get_contents(base_path('ai-service/classes_v2.json')), true);
        $this->assertCount(34, $labels);
        $this->assertSame($labels, config('plant_diseases.classes'));
        foreach (array_slice($labels, 18) as $label) {
            $d = Disease::where('class_key', $label)->firstOrFail();
            $this->assertTrue($d->is_active);
            $this->assertNotEmpty($d->bangla_description);
            $this->assertNotEmpty(config('plant_diseases.bn_names.'.$label));
        }
    }
}
