# Durchschnittssteuerung der Netzleistung

In den Sensoreinstellungen der Integration den kombinierten Netzbezug-/Einspeisesensor auswählen. Falls der Sensor bei Netzbezug positive Werte liefert, **Kombinierter Sensor meldet Netzbezug positiv** aktivieren. Der Regler rechnet intern mit positivem Netzbezug und negativer Einspeisung in Watt.

Bei einem schaltbaren Verbraucher unter **Einschränkungen** die **Durchschnittssteuerung der Netzleistung** aktivieren. Der Modus ist standardmäßig aus. Ein- und Ausschaltfenster sind unabhängig zwischen 1 und 30 Minuten einstellbar. Beide stehen zunächst auf 15 Minuten.

- Ein ausgeschaltetes Gerät startet, wenn der Mittelwert mindestens 1500 W Einspeisung erreicht, sofern die Einschaltgrenze auf 1500 W steht.
- Ein eingeschaltetes Gerät stoppt, sobald der mittlere Netzbezug das Limit überschreitet. Bei 0 W Limit bleibt das Gerät bei genau 0 W an.
- Mindestlaufzeit und Mindestpause beziehen sich auf den beobachteten Gerätezustand. Beide beginnen mit einer Vorgabe von 0 Minuten.

Der Regler mittelt die Messungen zeitgewichtet über ein gleitendes Fenster. Er erfasst den Sensor im konfigurierten Reglerintervall und verwendet jede Messung bis zur nächsten. Nach einem Neustart, einem ungültigen Messwert oder einer Lücke von mehr als zwei Reglerintervallen wartet er mit automatischen Schaltentscheidungen auf ein vollständiges Fenster. Datenlücken müssen bei einer Abfrage sichtbar sein, um erkannt zu werden. Ein kurzes Reglerintervall liefert bei kleinen Fenstern mehr Messpunkte.

Planung, Tarife, Nennleistung, Schaltpuffer, Solarstartverzögerung und das allgemeine Schaltintervall wirken in diesem Modus nicht auf die Mittelwertentscheidung. Pro Reglerdurchlauf startet höchstens ein Verbraucher automatisch per Mittelwert, in Verbraucherpriorität. Wenn die normale Regelung im selben Durchlauf bereits einen Start vorsieht, wartet dieser Start bis zum nächsten Durchlauf.

Explizite Freigabe und Betriebszeit, Tagesgrenzen, EV-Schutz, konfigurierte Restlaufzeit und Batterie-Mindestladestand bleiben wirksam. Diese Regeln können Vorrang vor den Mindestzeiten haben. Pause setzt die automatische Regelung aus. Die manuelle Übersteuerung folgt den Prioritäten der Originalintegration. Der Modus ist für schaltbare Geräte ohne dynamische Stromregelung, Nur-Einschalten-Modus oder Geräteabhängigkeiten vorgesehen.

## Average grid power control

Select a combined import/export power sensor in the integration's sensor settings. Enable **Combined sensor reports import as positive** if the sensor reports positive values during import. The controller uses positive watts for import and negative watts for export.

Under an appliance's **Constraints**, enable **Average grid power control**. The mode defaults to off. The two windows can each be set from 1 to 30 minutes and default to 15 minutes. An off appliance starts at or above the configured average export, for example 1500 W. An on appliance stops when average import strictly exceeds the configured limit, for example 0 W. Both minimum state times default to zero and start from the observed device state.

The controller computes a time-weighted rolling average, holding each polled reading until the next sample. After a restart, an invalid reading or an observed gap longer than two controller intervals, average-based switching waits for a complete window. Choose a polling interval short enough to capture changes within the window.

Planning, tariffs, rated power, switch buffers, solar start delay and the regular switch interval do not affect average-based decisions. Up to one average-based start is issued per cycle in appliance priority order. A start scheduled by the regular controller takes precedence for that cycle. Enable conditions, operating hours, daily limits, EV protection, configured remaining-runtime conditions and battery minimum SoC can take precedence over minimum state times. Pause suspends automatic control. Manual override follows the upstream integration's rules. Use this mode for switchable appliances without dynamic current, on-only mode or appliance dependencies.
