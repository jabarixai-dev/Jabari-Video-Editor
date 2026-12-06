import json
SETS = {
"bible_1": ("Quiz bíblico: Génesis, Éxodo y Josué", """
¿Qué creó Dios el primer día?|La luz|La tierra seca|Las estrellas|Génesis 1:3
¿En qué día creó Dios al hombre?|El sexto día|El cuarto día|El tercer día|Génesis 1:27-31
¿Cómo se llamó el primer hombre?|Adán|Set|Enoc|Génesis 2:20
¿De qué formó Dios a la mujer?|De una costilla de Adán|Del polvo de la tierra|Del agua del río|Génesis 2:22
¿Quién tentó a Eva en el huerto del Edén?|La serpiente|Un león|Un águila|Génesis 3:1
¿Cuál era el oficio de Abel?|Pastor de ovejas|Agricultor|Pescador|Génesis 4:2
¿Qué hijo de Adán mató a su hermano?|Caín|Set|Lamec|Génesis 4:8
¿Quién caminó con Dios y fue llevado sin ver la muerte?|Enoc|Noé|Set|Génesis 5:24
¿Quién es la persona que más años vivió según la Biblia?|Matusalén|Noé|Adán|Génesis 5:27
¿Cuántas personas entraron en el arca de Noé?|Ocho|Doce|Dos|1 Pedro 3:20
¿Cuántos días y noches llovió durante el diluvio?|Cuarenta|Siete|Cien|Génesis 7:12
¿Qué ave regresó a Noé con una hoja de olivo?|La paloma|El cuervo|El águila|Génesis 8:11
¿Qué señal puso Dios como pacto con Noé?|El arco iris|Una estrella|Una nube|Génesis 9:13
¿Qué construyeron los hombres para alcanzar el cielo?|La torre de Babel|Un templo en Sinar|Una muralla gigante|Génesis 11:4
¿De qué ciudad salió Abraham?|Ur de los caldeos|Babilonia|Nínive|Génesis 11:31
¿Cómo se llamaba la esposa de Abraham?|Sara|Rebeca|Raquel|Génesis 17:15
¿Qué sobrino acompañó a Abraham a Canaán?|Lot|Esaú|Labán|Génesis 12:5
¿Qué ciudades destruyó Dios con fuego y azufre?|Sodoma y Gomorra|Nínive y Babilonia|Jericó y Hai|Génesis 19:24
¿En qué se convirtió la esposa de Lot al mirar atrás?|En estatua de sal|En una piedra|En una columna de humo|Génesis 19:26
¿Cómo se llamó el hijo prometido de Abraham y Sara?|Isaac|Ismael|Jacob|Génesis 21:3
¿Dónde pidió Dios a Abraham ofrecer a Isaac?|En la tierra de Moriah|En el monte Sinaí|En el monte Carmelo|Génesis 22:2
¿Qué proveyó Dios en lugar de Isaac?|Un carnero|Un becerro|Una paloma|Génesis 22:13
¿Con quién se casó Isaac?|Rebeca|Lea|Raquel|Génesis 24:67
¿Cómo se llamaban los hijos gemelos de Isaac?|Esaú y Jacob|Caín y Abel|Efraín y Manasés|Génesis 25:24-26
¿Qué entregó Esaú a cambio de un plato de lentejas?|Su primogenitura|Su ganado|Su espada|Génesis 25:33-34
¿Qué vio Jacob en sueños en Betel?|Una escalera al cielo|Una zarza ardiendo|Un carro de fuego|Génesis 28:12
¿Cuántos años trabajó Jacob primero por Raquel?|Siete|Tres|Cuarenta|Génesis 29:20
¿Qué nuevo nombre recibió Jacob después de luchar con Dios?|Israel|Judá|Isaac|Génesis 32:28
¿Cuántos hijos varones tuvo Jacob?|Doce|Diez|Siete|Génesis 35:22
¿Qué regalo especial dio Jacob a su hijo José?|Una túnica de colores|Un anillo de oro|Una espada|Génesis 37:3
¿Por cuántas monedas de plata vendieron a José?|Veinte|Treinta|Diez|Génesis 37:28
¿Quién compró a José en Egipto?|Potifar|Labán|Faraón|Génesis 37:36
¿Qué interpretó José para el faraón?|Sus sueños|Una estrella|Un escrito en la pared|Génesis 41:25
¿Cuántos años de abundancia vendrían sobre Egipto?|Siete|Doce|Tres|Génesis 41:29
¿En qué región de Egipto se estableció la familia de Jacob?|Gosén|Sinaí|Canaán|Génesis 47:6
¿Dónde pusieron al bebé Moisés para salvarlo?|En una arquilla de juncos en el río|En un pozo|En una cueva|Éxodo 2:3
¿Quién encontró a Moisés en el río?|La hija del faraón|Miriam|Séfora|Éxodo 2:5
¿A qué tierra huyó Moisés después de matar al egipcio?|Madián|Canaán|Edom|Éxodo 2:15
¿Cómo se le apareció Dios a Moisés?|En una zarza ardiendo|En una nube|En un torbellino|Éxodo 3:2
¿Quién fue el portavoz de Moisés ante el faraón?|Aarón|Josué|Caleb|Éxodo 4:14-16
¿Cuál fue la primera plaga de Egipto?|El agua convertida en sangre|Las ranas|Las tinieblas|Éxodo 7:20
¿Cuál fue la última plaga de Egipto?|La muerte de los primogénitos|Las langostas|El granizo|Éxodo 12:29
¿Qué pusieron en los dinteles de las puertas en la Pascua?|Sangre de cordero|Aceite|Agua|Éxodo 12:7
¿Qué mar cruzaron los israelitas en seco?|El Mar Rojo|El Mar Muerto|El mar de Galilea|Éxodo 14:21-22
¿Qué alimento cayó del cielo en el desierto?|El maná|El pan de cebada|Las uvas|Éxodo 16:15
¿De dónde hizo salir agua Moisés al golpearla?|De la peña|De un árbol|De una cueva|Éxodo 17:6
¿En qué monte recibió Moisés la ley?|Sinaí|Carmelo|Hermón|Éxodo 19:20
¿Cuántos mandamientos dio Dios en el Sinaí?|Diez|Doce|Siete|Éxodo 20:1-17
¿Qué hizo el pueblo mientras Moisés estaba en el monte?|Un becerro de oro|Una serpiente de bronce|Una torre|Éxodo 32:4
¿Cuántos años anduvo Israel por el desierto?|Cuarenta|Veinte|Setenta|Números 14:33
¿Qué animal habló a Balaam?|Una asna|Un camello|Un caballo|Números 22:28
¿Qué dos espías animaron al pueblo a entrar en la tierra?|Josué y Caleb|Aarón y Hur|Moisés y Aarón|Números 14:6-9
¿Quién sucedió a Moisés como líder de Israel?|Josué|Caleb|Aarón|Deuteronomio 34:9
¿Qué río cruzó Israel para entrar en Canaán?|El Jordán|El Nilo|El Éufrates|Josué 3:17
¿Quién escondió a los espías en Jericó?|Rahab|Débora|Jael|Josué 2:4-6
¿Cuántas veces rodearon Jericó el séptimo día?|Siete|Tres|Doce|Josué 6:15
¿Qué ciudad cayó después de que sonaron las trompetas y el pueblo gritó?|Jericó|Hai|Gaza|Josué 6:20
¿Qué detuvo Dios para ayudar a Josué en la batalla?|El sol y la luna|El río|El viento|Josué 10:12-13
¿Cuántos años tenía Moisés cuando murió?|Ciento veinte|Cien|Ochenta|Deuteronomio 34:7
¿Qué título tiene el primer libro de la Biblia?|Génesis|Éxodo|Levítico|Génesis 1:1
¿Cómo se llamó la hermana mayor de Moisés?|Miriam|Séfora|Débora|Éxodo 15:20
¿Qué dividió Dios para que Israel pasara el Jordán?|Las aguas del río|El desierto|Una montaña|Josué 3:16
"""),
"bible_2": ("Quiz bíblico: Jueces, Reyes, Profetas y Salmos", """
¿Qué juez derrotó a Madián con trescientos hombres?|Gedeón|Sansón|Barac|Jueces 7:7
¿Qué profetisa fue jueza de Israel junto a Barac?|Débora|Jael|Rut|Jueces 4:4
¿Dónde estaba la fuerza de Sansón?|En su cabello sin cortar|En su espada|En su capa|Jueces 16:17
¿Quién traicionó a Sansón?|Dalila|Rahab|Jezabel|Jueces 16:18
¿A qué ciudad volvió Rut con Noemí?|Belén|Jericó|Nazaret|Rut 1:19
¿Con quién se casó Rut?|Booz|Elimelec|Obed|Rut 4:13
¿Quién fue la madre de Samuel?|Ana|Penina|Abigail|1 Samuel 1:20
¿A quién servía el niño Samuel en el templo?|Elí|Saúl|Aarón|1 Samuel 3:1
¿Quién fue el primer rey de Israel?|Saúl|David|Salomón|1 Samuel 10:1
¿A quién ungió Samuel como rey en Belén?|David|Jonatán|Absalón|1 Samuel 16:13
¿Qué oficio tenía David de joven?|Pastor de ovejas|Carpintero|Soldado|1 Samuel 16:11
¿Qué gigante filisteo venció David?|Goliat|Og|Sísara|1 Samuel 17:50
¿Con qué arma venció David a Goliat?|Una honda y una piedra|Una espada|Una lanza|1 Samuel 17:49
¿Quién fue el gran amigo de David, hijo del rey Saúl?|Jonatán|Joab|Abner|1 Samuel 18:1
¿Qué rey pecó con Betsabé?|David|Saúl|Salomón|2 Samuel 11:4
¿Qué profeta confrontó a David por su pecado?|Natán|Samuel|Elías|2 Samuel 12:7
¿Qué hijo de David se rebeló contra él?|Absalón|Jonatán|Joab|2 Samuel 15:10
¿Qué ciudad conquistó David y convirtió en capital?|Jerusalén|Samaria|Betel|2 Samuel 5:7
¿Qué objeto sagrado llevó David a Jerusalén?|El arca del pacto|El candelabro|El altar|2 Samuel 6:12
¿Qué rey construyó el templo en Jerusalén?|Salomón|David|Josías|1 Reyes 6:1
¿Qué pidió Salomón a Dios?|Sabiduría|Riquezas|Larga vida|1 Reyes 3:9
¿Qué reina visitó a Salomón?|La reina de Sabá|Ester|Jezabel|1 Reyes 10:1
¿Qué hijo de Salomón reinaba cuando el reino se dividió?|Roboam|Absalón|Ezequías|1 Reyes 12:1-20
¿Qué rey malvado se casó con Jezabel?|Acab|Jehú|Joás|1 Reyes 16:30-31
¿Qué profeta desafió a los profetas de Baal en el monte Carmelo?|Elías|Eliseo|Jeremías|1 Reyes 18:19-39
¿Cómo fue llevado Elías al cielo?|En un torbellino con carro de fuego|En una nube|Con un ángel|2 Reyes 2:11
¿Quién recibió el manto de Elías?|Eliseo|Giezi|Jonás|2 Reyes 2:13
¿Qué general sirio fue sanado de lepra?|Naamán|Hazael|Ben-adad|2 Reyes 5:14
¿Cuántas veces se bañó Naamán en el Jordán?|Siete|Tres|Doce|2 Reyes 5:14
¿Qué rey encontró el libro de la ley en el templo y reformó el reino?|Josías|Acaz|Manasés|2 Reyes 22:8
¿Qué profeta dijo "Heme aquí, envíame a mí"?|Isaías|Ezequiel|Daniel|Isaías 6:8
¿Qué profeta anunció que una virgen concebiría y daría a luz un hijo?|Isaías|Jeremías|Joel|Isaías 7:14
¿Qué profeta anunció que el Mesías nacería en Belén?|Miqueas|Oseas|Amós|Miqueas 5:2
¿Qué profeta fue echado en una cisterna de lodo?|Jeremías|Isaías|Habacuc|Jeremías 38:6
¿Qué profeta vio un valle de huesos secos?|Ezequiel|Daniel|Zacarías|Ezequiel 37:1-10
¿Quién fue echado al foso de los leones?|Daniel|José|Jonás|Daniel 6:16
¿Quiénes fueron echados al horno de fuego?|Sadrac, Mesac y Abed-nego|Daniel, Esdras y Elías|Esdras, Nehemías y Hageo|Daniel 3:20-23
¿Qué rey de Babilonia soñó con una estatua enorme?|Nabucodonosor|Belsasar|Darío|Daniel 2:31
¿Qué profeta fue tragado por un gran pez?|Jonás|Joel|Abdías|Jonás 1:17
¿A qué ciudad fue enviado Jonás a predicar?|Nínive|Babilonia|Tiro|Jonás 1:2
¿Quién dirigió la reconstrucción del muro de Jerusalén?|Nehemías|Esdras|Zorobabel|Nehemías 2:17-18
¿Qué reina judía salvó a su pueblo en Persia?|Ester|Vasti|Débora|Ester 4:16
¿Quién fue el primo y tutor de Ester?|Mardoqueo|Amán|Joab|Ester 2:7
¿Qué hombre perdió todo pero siguió confiando en Dios?|Job|Jacob|Lot|Job 1:21
¿Cuántos amigos fueron a consolar a Job?|Tres|Dos|Cinco|Job 2:11
Completa: "Jehová es mi pastor..."|Nada me faltará|No tendré temor|Me guardará|Salmos 23:1
¿Qué libro de la Biblia tiene 150 capítulos?|Salmos|Proverbios|Isaías|Salmos 150
¿Quién escribió la mayor parte de los Salmos?|David|Salomón|Asaf|Salmos 72:20
¿Qué libro dice "El temor de Jehová es el principio de la sabiduría"?|Proverbios|Eclesiastés|Job|Proverbios 9:10
¿Quién escribió la mayor parte de Proverbios?|Salomón|David|Moisés|Proverbios 1:1
Completa: "Fíate de Jehová de todo tu corazón..."|Y no te apoyes en tu propia prudencia|Y él te dará riquezas|Y nunca tendrás miedo|Proverbios 3:5
¿Qué libro dice "Todo tiene su tiempo"?|Eclesiastés|Proverbios|Cantares|Eclesiastés 3:1
¿Qué profeta se casó con Gomer?|Oseas|Amós|Nahúm|Oseas 1:3
¿Qué profeta era pastor y recogía higos silvestres?|Amós|Joel|Malaquías|Amós 7:14
¿Qué profeta anunció que Dios derramaría su Espíritu sobre toda carne?|Joel|Hageo|Sofonías|Joel 2:28
¿Cuál es el último libro del Antiguo Testamento?|Malaquías|Zacarías|Daniel|Malaquías 4:6
¿En qué monte se edificó el templo de Salomón?|El monte Moriah|El monte Carmelo|El monte Sinaí|2 Crónicas 3:1
"""),
"bible_3": ("Quiz bíblico: La vida y los milagros de Jesús", """
¿En qué ciudad nació Jesús?|Belén|Nazaret|Jerusalén|Mateo 2:1
¿Cómo se llamaba la madre de Jesús?|María|Marta|Isabel|Lucas 1:30-31
¿Quién anunció a María que tendría un hijo?|El ángel Gabriel|El ángel Miguel|El profeta Elías|Lucas 1:26-31
¿Quién era el esposo de María?|José|Zacarías|Simeón|Mateo 1:16
¿A quién siguieron los magos de oriente?|A una estrella|A un ángel|A un pastor|Mateo 2:1-2
¿Qué rey quiso matar al niño Jesús?|Herodes|César Augusto|Pilato|Mateo 2:16
¿A qué país huyó la familia de Jesús?|Egipto|Siria|Grecia|Mateo 2:13-14
¿Cuántos años tenía Jesús cuando se quedó en el templo?|Doce|Ocho|Quince|Lucas 2:42
¿Quién bautizó a Jesús?|Juan el Bautista|Pedro|Santiago|Mateo 3:13
¿En qué río fue bautizado Jesús?|El Jordán|El Nilo|El Éufrates|Mateo 3:13
¿Qué descendió sobre Jesús cuando fue bautizado?|El Espíritu como paloma|Fuego del cielo|Un ángel|Mateo 3:16
¿De qué se alimentaba Juan el Bautista?|Langostas y miel silvestre|Pan y pescado|Higos y dátiles|Mateo 3:4
¿Cuántos días ayunó Jesús en el desierto?|Cuarenta|Siete|Veinte|Mateo 4:2
¿Cuántos discípulos escogió Jesús?|Doce|Siete|Setenta|Lucas 6:13
¿Qué hermanos pescadores fueron de los primeros llamados?|Simón Pedro y Andrés|Felipe y Natanael|Mateo y Tomás|Mateo 4:18-19
¿Qué cobrador de impuestos fue llamado discípulo?|Mateo|Pedro|Juan|Mateo 9:9
¿Quiénes eran los hijos de Zebedeo?|Jacobo y Juan|Pedro y Andrés|Felipe y Bartolomé|Mateo 4:21
¿Cuál fue el primer milagro de Jesús?|Convirtió el agua en vino|Sanó a un ciego|Multiplicó los panes|Juan 2:1-11
¿En qué lugar fue la boda donde hizo ese milagro?|Caná de Galilea|Belén|Capernaum|Juan 2:1
¿Cómo se llama el sermón que empieza con las bienaventuranzas?|El Sermón del Monte|El Sermón del Templo|El Sermón del Mar|Mateo 5:1-3
¿Qué oración enseñó Jesús a sus discípulos?|El Padre Nuestro|El Credo|El Salmo 23|Mateo 6:9
¿Cuántos panes y peces tenían para alimentar a cinco mil?|Cinco panes y dos peces|Siete panes y tres peces|Doce panes y un pez|Mateo 14:17
¿Cuántas canastas de sobras recogieron?|Doce|Siete|Cinco|Mateo 14:20
¿Qué hizo Jesús durante la tempestad en el mar?|Calmó el viento y el mar|Se escondió en la barca|Huyó a la orilla|Marcos 4:39
¿Qué discípulo caminó sobre el agua hacia Jesús?|Pedro|Juan|Andrés|Mateo 14:29
¿A quién resucitó Jesús después de cuatro días en la tumba?|Lázaro|El hijo de la viuda|Jairo|Juan 11:43-44
¿Cómo se llamaban las hermanas de Lázaro?|Marta y María|Ana y Lea|Rut y Noemí|Juan 11:1
¿Quién subió a un sicómoro para ver a Jesús?|Zaqueo|Bartimeo|Nicodemo|Lucas 19:2-4
¿Quién fue de noche a hablar con Jesús?|Nicodemo|José de Arimatea|Zaqueo|Juan 3:1-2
¿Dónde habló Jesús con la mujer samaritana?|En un pozo|En el templo|En una barca|Juan 4:6-7
¿Cómo se llama la parábola del hijo que gastó su herencia?|El hijo pródigo|El buen samaritano|El sembrador|Lucas 15:11-32
¿Quién ayudó al hombre herido en el camino a Jericó?|Un samaritano|Un sacerdote|Un levita|Lucas 10:33
¿Qué sembraba el sembrador de la parábola?|Semilla|Sal|Levadura|Mateo 13:3
¿Qué animal buscó el pastor que perdió uno de cien?|Una oveja|Una cabra|Un buey|Lucas 15:4
¿Cuántas vírgenes había en la parábola de las diez vírgenes?|Diez|Siete|Doce|Mateo 25:1
¿A qué semilla comparó Jesús el reino de los cielos?|A la semilla de mostaza|A la de trigo|A la de cebada|Mateo 13:31-32
¿Qué ciego gritó "Hijo de David, ten misericordia de mí"?|Bartimeo|Zaqueo|Lázaro|Marcos 10:46-47
¿Qué hizo Jesús en el templo con los cambistas?|Volcó sus mesas|Los bendijo|Los ignoró|Juan 2:15
¿Qué lavó Jesús a sus discípulos en la última cena?|Los pies|Las manos|Los ojos|Juan 13:5
¿Qué fiesta celebró Jesús con sus discípulos antes de morir?|La Pascua|Pentecostés|Los Tabernáculos|Lucas 22:15
¿Cuál dijo Jesús que es el mayor mandamiento?|Amar a Dios y al prójimo|Guardar el sábado|Dar el diezmo|Mateo 22:37-39
¿Qué discípulo traicionó a Jesús?|Judas Iscariote|Tomás|Santiago|Mateo 26:14-16
¿Por cuántas monedas de plata lo traicionó?|Treinta|Diez|Cincuenta|Mateo 26:15
¿En qué lugar oró Jesús antes de ser arrestado?|Getsemaní|Betel|Siloé|Mateo 26:36
¿Qué discípulo cortó la oreja del siervo del sumo sacerdote?|Pedro|Juan|Santiago|Juan 18:10
¿Quién negó a Jesús tres veces?|Pedro|Juan|Andrés|Mateo 26:75
¿Qué animal cantó después de la negación de Pedro?|Un gallo|Un búho|Una paloma|Mateo 26:74
¿Qué gobernador romano juzgó a Jesús?|Poncio Pilato|Herodes|Félix|Mateo 27:2
¿Qué preso fue liberado en lugar de Jesús?|Barrabás|Dimas|Caifás|Mateo 27:26
¿En qué lugar fue crucificado Jesús?|El Gólgota|Getsemaní|El monte de los Olivos|Mateo 27:33
¿Quién pidió el cuerpo de Jesús para sepultarlo?|José de Arimatea|Pedro|Judas|Mateo 27:57-60
¿Quién fue la primera en ver a Jesús resucitado?|María Magdalena|Marta|Salomé|Juan 20:14-16
¿Al cabo de cuántos días resucitó Jesús?|Al tercer día|Al séptimo día|Al día siguiente|Lucas 24:46
¿Hacia qué lugar caminaban los dos discípulos cuando Jesús los acompañó?|Emaús|Damasco|Jericó|Lucas 24:13-15
¿Qué discípulo dudó de la resurrección hasta ver las marcas?|Tomás|Pedro|Felipe|Juan 20:25
¿Qué hizo Jesús ante sus discípulos después de cuarenta días?|Ascendió al cielo|Volvió a Belén|Se fue a Egipto|Hechos 1:9
¿Qué dijo Jesús que es él en Juan 14:6?|El camino, la verdad y la vida|La luz del templo|El maestro de todos|Juan 14:6
¿Qué prometió Jesús enviar para consolar a sus discípulos?|El Espíritu Santo|Un ángel|Un profeta|Juan 14:26
¿Quién fue la madre de Juan el Bautista?|Elisabet|María Magdalena|Ana|Lucas 1:57-60
¿Qué mujer ungió los pies de Jesús con perfume y los secó con su cabello?|María, hermana de Lázaro|Marta|Salomé|Juan 12:3
"""),
"bible_4": ("Quiz bíblico: Hechos, Cartas y Apocalipsis", """
¿Qué fiesta se celebraba cuando descendió el Espíritu Santo?|Pentecostés|La Pascua|Los Tabernáculos|Hechos 2:1
¿Cómo se vieron las lenguas sobre los discípulos?|Como de fuego|Como palomas|Como estrellas|Hechos 2:3
¿Quién predicó el sermón del día de Pentecostés?|Pedro|Pablo|Esteban|Hechos 2:14
¿Cuántas personas se añadieron ese día a la iglesia?|Unas tres mil|Quinientas|Doce mil|Hechos 2:41
¿Qué pareja mintió sobre el precio de una propiedad?|Ananías y Safira|Aquila y Priscila|Marta y María|Hechos 5:1-2
¿Quién fue el primer mártir cristiano?|Esteban|Jacobo|Pedro|Hechos 7:59-60
¿Quién aprobaba la muerte de Esteban?|Saulo|Bernabé|Felipe|Hechos 8:1
¿En qué camino se le apareció Jesús a Saulo?|El camino a Damasco|El camino a Jericó|El camino a Emaús|Hechos 9:3
¿Qué le pasó a Saulo después de ver la luz?|Quedó ciego|Quedó mudo|Cayó enfermo|Hechos 9:8
¿Quién oró por Saulo para que recuperara la vista?|Ananías|Bernabé|Silas|Hechos 9:17
¿A quién resucitó Pedro en Jope?|A Dorcas|A Lázaro|A Eutico|Hechos 9:40
¿Qué centurión recibió el Espíritu Santo con su familia?|Cornelio|Julio|Longino|Hechos 10:44
¿Quién fue liberado de la cárcel por un ángel?|Pedro|Esteban|Jacobo|Hechos 12:7
¿Dónde fueron llamados cristianos por primera vez?|Antioquía|Jerusalén|Roma|Hechos 11:26
¿Quién acompañó a Pablo en su primer viaje misionero?|Bernabé|Silas|Timoteo|Hechos 13:2
¿Qué otro nombre usó Saulo?|Pablo|Pedro|Esteban|Hechos 13:9
¿En qué ciudad cantaron Pablo y Silas en la cárcel?|Filipos|Corinto|Éfeso|Hechos 16:25
¿Qué sucedió a medianoche en la cárcel de Filipos?|Un terremoto abrió las puertas|Cayó fuego del cielo|Llegó un ángel|Hechos 16:26
¿Qué joven discípulo acompañó a Pablo?|Timoteo|Esteban|Ananías|Hechos 16:1-3
¿En qué ciudad había un altar "al Dios no conocido"?|Atenas|Roma|Tesalónica|Hechos 17:22-23
¿Qué matrimonio hacía tiendas como Pablo?|Aquila y Priscila|Ananías y Safira|Zacarías y Elisabet|Hechos 18:2-3
¿Qué diosa adoraban en Éfeso?|Diana (Artemisa)|Atenea|Afrodita|Hechos 19:28
¿Qué joven se durmió y cayó de una ventana mientras Pablo predicaba?|Eutico|Timoteo|Silas|Hechos 20:9
¿Quién fue elegido para reemplazar a Judas?|Matías|Bernabé|Silas|Hechos 1:26
¿Qué le pasó al barco de Pablo rumbo a Roma?|Naufragó|Se incendió|Fue capturado|Hechos 27:41
¿En qué isla naufragó Pablo?|Malta|Creta|Chipre|Hechos 28:1
¿Qué animal mordió la mano de Pablo en la isla?|Una víbora|Un escorpión|Un lobo|Hechos 28:3
¿Cuál es el primer libro del Nuevo Testamento?|Mateo|Marcos|Juan|Mateo 1:1
¿Cuántos libros tiene el Nuevo Testamento?|Veintisiete|Treinta y nueve|Sesenta y seis|Nuevo Testamento
¿Quién escribió la carta a los Romanos?|Pablo|Pedro|Santiago|Romanos 1:1
Completa: "Por cuanto todos pecaron y están destituidos de..."|La gloria de Dios|El amor de Dios|La misericordia|Romanos 3:23
Completa: "Porque de tal manera amó Dios al mundo..."|Que ha dado a su Hijo unigénito|Que envió profetas|Que creó los cielos|Juan 3:16
¿Qué carta dice que a los que aman a Dios todas las cosas les ayudan a bien?|Romanos|Gálatas|Hebreos|Romanos 8:28
¿Qué carta contiene el famoso capítulo del amor?|1 Corintios|Gálatas|Filipenses|1 Corintios 13:4
¿Cuál de estos es fruto del Espíritu?|La paz|La envidia|Los celos|Gálatas 5:22
¿Qué carta habla de la armadura de Dios?|Efesios|Filipenses|Hebreos|Efesios 6:11
Completa: "Por gracia sois salvos por medio de..."|La fe|Las obras|La ley|Efesios 2:8
¿Qué carta dice "Todo lo puedo en Cristo que me fortalece"?|Filipenses|Colosenses|Tito|Filipenses 4:13
¿Qué carta define la fe como "la certeza de lo que se espera"?|Hebreos|Santiago|Judas|Hebreos 11:1
Completa: "La fe sin obras está..."|Muerta|Débil|Dormida|Santiago 2:26
Completa: "Si alguno está en Cristo..."|Nueva criatura es|Libre será|Siervo es|2 Corintios 5:17
¿Qué dice 1 Juan 4:8 sobre Dios?|Dios es amor|Dios es luz|Dios es justo|1 Juan 4:8
Completa: "Echando toda vuestra ansiedad sobre él, porque..."|Él tiene cuidado de vosotros|Él os dará riquezas|Él os llevará lejos|1 Pedro 5:7
¿Qué carta dice "Dios resiste a los soberbios"?|Santiago|Judas|Tito|Santiago 4:6
¿Qué carta dice que toda la Escritura es inspirada por Dios?|2 Timoteo|Tito|Hebreos|2 Timoteo 3:16
¿Qué oficio tenía Pedro antes de seguir a Jesús?|Pescador|Pastor|Carpintero|Mateo 4:18
¿Qué escritor del Nuevo Testamento era médico?|Lucas|Marcos|Timoteo|Colosenses 4:14
¿Quién escribió el cuarto evangelio?|Juan|Lucas|Marcos|Juan 21:24
¿Qué apóstol recibió el libro de Apocalipsis?|Juan|Pedro|Pablo|Apocalipsis 1:1
¿En qué isla estaba Juan cuando recibió la visión?|Patmos|Malta|Chipre|Apocalipsis 1:9
¿A cuántas iglesias se dirigen las cartas del Apocalipsis?|Siete|Doce|Tres|Apocalipsis 1:11
¿Cuántos jinetes aparecen al abrirse los primeros sellos?|Cuatro|Siete|Doce|Apocalipsis 6:1-8
¿Qué ciudad descendió del cielo según Apocalipsis?|La nueva Jerusalén|Babilonia|Belén|Apocalipsis 21:2
¿Qué hace Jesús a la puerta según Apocalipsis 3:20?|Llama|Duerme|Vigila|Apocalipsis 3:20
¿Cuál es el último libro de la Biblia?|Apocalipsis|Judas|Hebreos|Apocalipsis 22:21
¿Quién escribió las cartas a Timoteo?|Pablo|Pedro|Juan|1 Timoteo 1:1
¿Quién escribió la carta a Filemón?|Pablo|Juan|Lucas|Filemón 1:1
"""),
}
INTRO = "¡Hola a todos! Prepárense para el quiz bíblico. Verás una pregunta con tres respuestas: A, B y C. Elige la correcta antes de que termine el tiempo."
OUTRO = "¡Excelente! Gracias por jugar. Suscríbete y comparte este quiz con tu familia."
for name, (title, block) in SETS.items():
    items = []
    for line in block.strip().splitlines():
        p = [x.strip() for x in line.split("|")]
        assert len(p) >= 5, line
        items.append({"q": p[0], "a": p[1], "wrong": [p[2], p[3]], "ref": p[4], "exp": p[5] if len(p) > 5 else ""})
    json.dump({"title": title, "intro": INTRO, "outro": OUTRO, "items": items}, open(f"{name}.json", "w"), ensure_ascii=False, indent=1)
    print(name, len(items))
