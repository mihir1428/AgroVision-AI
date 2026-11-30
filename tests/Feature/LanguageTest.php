<?php

namespace Tests\Feature;

use App\Models\Disease;
use App\Models\Prediction;
use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\TestCase;

class LanguageTest extends TestCase
{
    use RefreshDatabase;

    public function test_guests_can_toggle_bengali_and_english(): void
    {
        $this->post('/language/bn')->assertRedirect();
        $this->get('/')->assertOk()->assertSee('পাতার ছবি থেকে পরিচিত উদ্ভিদ রোগ শনাক্ত করুন।');

        $this->post('/language/en')->assertRedirect();
        $this->get('/')->assertOk()->assertSee('Detect supported plant diseases from a leaf image.');
    }

    public function test_signed_in_user_language_choice_persists(): void
    {
        $user = User::factory()->create(['language' => 'en']);

        $this->actingAs($user)->post('/language/bn')->assertRedirect();
        $this->assertSame('bn', $user->fresh()->language);
        $this->get('/dashboard')->assertOk()->assertSee('সাম্প্রতিক স্ক্যান');

        $this->post('/language/en')->assertRedirect();
        $this->assertSame('en', $user->fresh()->language);
        $this->get('/dashboard')->assertOk()->assertSee('Recent scans');
    }

    public function test_prediction_name_top_three_and_guidance_follow_current_language(): void
    {
        $user = User::factory()->create(['language' => 'bn']);
        $disease = Disease::create([
            'class_key' => 'Tomato___Early_blight',
            'crop_name' => 'Tomato',
            'disease_name' => 'Early Blight',
            'description' => 'English description',
            'symptoms' => 'English symptoms',
            'cause' => 'English cause',
            'prevention' => 'English prevention',
            'management' => 'English management',
            'is_active' => true,
        ]);
        $prediction = Prediction::create([
            'user_id' => $user->id,
            'disease_id' => $disease->id,
            'image_path' => 'leaf-scans/example.jpg',
            'predicted_class' => 'Tomato___Early_blight',
            'confidence' => 0.9,
            'top_predictions' => [
                ['class' => 'Tomato___Early_blight', 'confidence' => 0.9],
                ['class' => 'Pepper___Bacterial_spot', 'confidence' => 0.08],
            ],
            'status' => 'completed',
            'is_demo' => false,
        ]);

        $this->actingAs($user)
            ->get('/predictions/' . $prediction->id)
            ->assertOk()
            ->assertSee('টমেটো · আর্লি ব্লাইট')
            ->assertSee('ক্যাপসিকাম · ব্যাকটেরিয়াজনিত দাগ')
            ->assertSee('আর্লি ব্লাইট টমেটোর একটি ছত্রাকজনিত রোগ।');

        $this->post('/language/en')->assertRedirect();
        $this->get('/predictions/' . $prediction->id)
            ->assertOk()
            ->assertSee('English description')
            ->assertSee('Pepper · Bacterial spot', false);
    }

    public function test_invalid_language_is_rejected(): void
    {
        $this->post('/language/fr')->assertNotFound();
    }
}
