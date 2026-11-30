<?php

use App\Http\Controllers\Admin\AdminDashboardController;
use App\Http\Controllers\Admin\DiseaseController as AdminDiseaseController;
use App\Http\Controllers\Admin\PredictionController as AdminPredictionController;
use App\Http\Controllers\Admin\UserController as AdminUserController;
use App\Http\Controllers\AuthController;
use App\Http\Controllers\DashboardController;
use App\Http\Controllers\FeedbackController;
use App\Http\Controllers\LanguageController;
use App\Http\Controllers\NotificationController;
use App\Http\Controllers\PredictionController;
use Illuminate\Support\Facades\Route;

Route::view('/', 'welcome')->name('home');
Route::post('/language/{locale}', [LanguageController::class, 'switch'])
    ->whereIn('locale', ['bn', 'en'])
    ->middleware('throttle:30,1')
    ->name('language.switch');

Route::middleware('guest')->group(function () {
    Route::get('/login', [AuthController::class, 'showLogin'])->name('login');
    Route::post('/login', [AuthController::class, 'login'])->middleware('throttle:10,1');
    Route::get('/register', [AuthController::class, 'showRegister'])->name('register');
    Route::post('/register', [AuthController::class, 'register'])->middleware('throttle:5,1');
});

Route::middleware('auth')->group(function () {
    Route::post('/logout', [AuthController::class, 'logout'])->name('logout');
    Route::get('/dashboard', DashboardController::class)->name('dashboard');

    Route::get('/scan', [PredictionController::class, 'create'])->name('predictions.create');
    Route::post('/scan', [PredictionController::class, 'store'])->name('predictions.store')->middleware('throttle:20,1');
    Route::get('/history', [PredictionController::class, 'index'])->name('predictions.index');
    Route::get('/predictions/{prediction}', [PredictionController::class, 'show'])->name('predictions.show');
    Route::get('/predictions/{prediction}/status', [PredictionController::class, 'status'])->name('predictions.status');
    Route::post('/predictions/{prediction}/retry', [PredictionController::class, 'retry'])->name('predictions.retry');
    Route::delete('/predictions/{prediction}', [PredictionController::class, 'destroy'])->name('predictions.destroy');
    Route::post('/predictions/{prediction}/feedback', [FeedbackController::class, 'store'])->name('feedback.store');

    Route::get('/notifications/latest', [NotificationController::class, 'latest'])->name('notifications.latest');
    Route::post('/notifications/{notification}/read', [NotificationController::class, 'read'])->name('notifications.read');
    Route::post('/notifications/read-all', [NotificationController::class, 'readAll'])->name('notifications.read-all');

    Route::prefix('admin')->name('admin.')->middleware('admin')->group(function () {
        Route::get('/', AdminDashboardController::class)->name('dashboard');
        Route::get('evaluation', function () {
            $path = resource_path('data/model-evaluation.json');
            $metrics = is_file($path) ? json_decode(file_get_contents($path), true) : null;
            return view('admin.evaluation', compact('metrics'));
        })->name('evaluation');
        Route::get('users', [AdminUserController::class, 'index'])->name('users.index');
        Route::patch('users/{user}/status', [AdminUserController::class, 'setStatus'])->name('users.status');
        Route::delete('users/{user}', [AdminUserController::class, 'destroy'])->name('users.destroy');
        Route::resource('diseases', AdminDiseaseController::class)->except('show');
        Route::get('predictions', [AdminPredictionController::class, 'index'])->name('predictions.index');
    });
});
