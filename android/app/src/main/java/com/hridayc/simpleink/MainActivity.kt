package com.hridayc.simpleink

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.hridayc.simpleink.ui.MainAppScreen
import com.hridayc.simpleink.ui.SignInScreen
import com.hridayc.simpleink.ui.SimpleInkViewModel
import com.hridayc.simpleink.ui.theme.SimpleInkTheme

class MainActivity : ComponentActivity() {
    private val viewModel: SimpleInkViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            SimpleInkTheme {
                if (viewModel.isSignedIn) {
                    MainAppScreen(vm = viewModel)
                } else {
                    SignInScreen(vm = viewModel)
                }
            }
        }
    }
}
