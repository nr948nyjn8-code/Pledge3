import { Tabs } from 'expo-router/tabs';
import { ColorValue, Text } from 'react-native';
import { useSlip } from '@/lib/slip';
import { C } from '@/lib/theme';

const icon = (glyph: string) => ({ color }: { color: ColorValue }) => <Text style={{ color, fontSize: 20, fontWeight: '700' }}>{glyph}</Text>;

export default function TabsLayout() {
  const { legs } = useSlip();
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: C.accent,
        tabBarInactiveTintColor: C.ink,
        tabBarStyle: { backgroundColor: C.bg, borderTopColor: C.line, height: 64, paddingTop: 6 },
        tabBarLabelStyle: { fontSize: 11, fontWeight: '700' },
        headerStyle: { backgroundColor: C.bg },
        headerTitleStyle: { fontWeight: '800', color: C.ink },
        headerShadowVisible: false,
        sceneStyle: { backgroundColor: C.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Home', headerShown: false, tabBarIcon: icon('⌂') }} />
      <Tabs.Screen name="games" options={{ title: 'Games', headerShown: false, tabBarIcon: icon('⚽') }} />
      <Tabs.Screen name="live" options={{ title: 'Live', headerShown: false, tabBarIcon: icon('◉') }} />
      <Tabs.Screen name="research" options={{ title: 'Research', tabBarIcon: icon('▥') }} />
      <Tabs.Screen
        name="slips"
        options={{
          title: 'My Slips', tabBarIcon: icon('❏'),
          tabBarBadge: legs.length ? legs.length : undefined,
          tabBarBadgeStyle: { backgroundColor: C.accent, color: C.bg, fontWeight: '800' },
        }}
      />
    </Tabs>
  );
}
