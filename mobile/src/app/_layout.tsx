import { DarkTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { Platform, View } from 'react-native';
import { CompetitionProvider } from '@/lib/competition';
import { OddsFormatProvider } from '@/lib/oddsFormat';
import { SlipProvider } from '@/lib/slip';
import { C } from '@/lib/theme';

const theme = { ...DarkTheme, colors: { ...DarkTheme.colors, background: C.bg, card: C.bg, text: C.ink, border: C.line, primary: C.accent } };

export default function RootLayout() {
  return (
    <ThemeProvider value={theme}>
      <CompetitionProvider>
      <OddsFormatProvider>
      <SlipProvider>
        <StatusBar style="light" />
        {/* on a desktop browser keep the phone-width column centred */}
        <View style={{ flex: 1, backgroundColor: '#050810' }}>
          <View style={{ flex: 1, width: '100%', maxWidth: Platform.OS === 'web' ? 560 : undefined, alignSelf: 'center', backgroundColor: C.bg }}>
            <Stack
              screenOptions={{
                headerStyle: { backgroundColor: C.bg },
                headerTitleStyle: { fontWeight: '800', color: C.ink },
                headerTintColor: C.accent,
                headerShadowVisible: false,
                contentStyle: { backgroundColor: C.bg },
              }}
            >
              <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
              <Stack.Screen name="match/[id]" options={{ title: 'Match' }} />
              <Stack.Screen name="team/[name]" options={{ title: 'Team' }} />
              <Stack.Screen name="live/[id]" options={{ title: 'Live' }} />
              <Stack.Screen name="rules" options={{ title: 'Your rules' }} />
              <Stack.Screen name="how" options={{ title: 'How it works' }} />
              <Stack.Screen name="diary" options={{ title: 'Results diary' }} />
              <Stack.Screen name="plan" options={{ title: 'My plan' }} />
            </Stack>
          </View>
        </View>
      </SlipProvider>
      </OddsFormatProvider>
      </CompetitionProvider>
    </ThemeProvider>
  );
}
